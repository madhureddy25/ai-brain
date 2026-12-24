// The stop service of the AI Brain, in Go. It does exactly what src/aibrain/core.py does and speaks the same language, so
// either one can be used. It needs nothing but this one file: no Python, no other library.
//
//	aibrain-core --home FOLDER
//
// Nothing can happen without a permit from here, and the permit is written to the log before the action starts. A stop
// flips the switch first, then ends the agents, and only reports back when nothing is still running. Silence counts as a
// stop: if a brain goes quiet, its agents are ended and the stop holds.
package main

import (
	"bufio"
	"crypto/hmac"
	"crypto/rand"
	"crypto/sha256"
	"encoding/hex"
	"flag"
	"fmt"
	"net"
	"os"
	"os/exec"
	"os/signal"
	"path/filepath"
	"strings"
	"sync"
	"sync/atomic"
	"syscall"
	"time"
)

const (
	deadAfter = 1500 * time.Millisecond // of silence, before a brain counts as dead
	fullCheck = 30 * time.Second        // between two complete readings of the log
	longRest  = 10 * time.Second        // the longest time that a machine may ask for, to brake until it stands
	stuck     = 500 * time.Millisecond  // if nobody has got the lock for this long, the stop boxes get no more right answers
	version   = "0.3.0"
	maxLine   = 1_000_000
)

var (
	wait    = map[string]time.Duration{Kill: 500 * time.Millisecond, Finish: 30 * time.Second, Pause: 30 * time.Second}
	longLog = int64(100_000)
)

func randomHex(n int) string {
	b := make([]byte, n)
	if _, err := rand.Read(b); err != nil {
		panic(err)
	}
	return hex.EncodeToString(b)
}

// ---------------------------------------------------------------------------------------------- programs to end

type Target struct {
	docker string
	pid    int
	born   string
	group  bool
}

func readTarget(o object) (Target, bool) {
	if text(o, "kind") == "docker" {
		return Target{docker: text(o, "name")}, text(o, "name") != ""
	}
	pid, ok := number(o, "pid")
	group, _ := o["group"].(bool)
	return Target{pid: int(pid), born: text(o, "born"), group: group}, ok
}

func (t Target) alive() bool {
	if t.docker != "" {
		return false // "docker kill" reports by itself
	}
	b, runs := born(t.pid)
	return runs && (b == t.born || b == "?" || t.born == "?")
}

func (t Target) kill() {
	if t.docker != "" {
		cmd := exec.Command("docker", "kill", t.docker)
		if cmd.Start() == nil {
			timer := time.AfterFunc(10*time.Second, func() { cmd.Process.Kill() })
			cmd.Wait()
			timer.Stop()
		}
		return
	}
	if t.pid <= 1 || t.pid == os.Getpid() { // 0, 1 and negative numbers mean "many programs" to the system
		return
	}
	if b, runs := born(t.pid); onWindows && (!runs || b == t.born || b == "?" || t.born == "?") || t.alive() {
		killNow(t.pid, t.group)
	}
}

func waitDead(ts map[string]Target, limit time.Duration) []string {
	end := time.Now().Add(limit)
	for {
		left := []string{}
		for n, t := range ts {
			if t.alive() {
				left = append(left, n)
			}
		}
		if len(left) == 0 || time.Now().After(end) {
			sortStrings(left)
			return left
		}
		time.Sleep(2 * time.Millisecond)
	}
}

// ---------------------------------------------------------------------------------------------- the service

type Brain struct {
	id, name string
	proc     *Target
	beat     time.Time
	targets  map[string]Target
	gone     bool
}

// Box is a stop box: a small chip with relays between the battery and the motors of a machine.
type Box struct {
	name string
	key  []byte
	on   bool // the motors have power, or may have it
}

type Core struct {
	mu      sync.Mutex
	changed chan struct{} // closed and replaced whenever something changes, for those who wait
	home    string
	latch   string
	token   string
	trust   *Trust
	state   *State
	log     *Log
	why     string
	who     string
	tick    time.Time // renewed ten times a second; an old value means that we stood still
	brains  map[string]*Brain
	boxes   map[*Box]bool
	rest    map[int64]time.Duration // open actions of machines that move: how long until they stand
	print   string                  // fingerprint of this program. After an update it tells an old service from a new one

	// for the stop boxes, which ask without the lock
	began   time.Time
	free    atomic.Int64 // when the lock was last seen free, in a service that had not stood still; ns since `began`
	power   atomic.Bool  // the state allows it
	noPower atomic.Bool  // a kill sets this before it even waits for the lock
}

func newCore(home string) (*Core, error) {
	trust, err := loadTrust(home)
	if err != nil {
		return nil, err
	}
	second, err := os.ReadFile(filepath.Join(home, "second_copy.txt"))
	if err != nil {
		return nil, err
	}
	key, err := os.ReadFile(filepath.Join(home, "keys", "log.key"))
	if err != nil {
		return nil, err
	}
	log, err := newLog(filepath.Join(home, "logs"), strings.TrimSpace(string(second)), key)
	if err != nil {
		return nil, err
	}
	if err := os.MkdirAll(filepath.Join(home, "state"), 0o700); err != nil {
		return nil, err
	}
	c := &Core{home: home, latch: filepath.Join(home, "state", "STOPPED"), token: randomHex(24), trust: trust, state: newState(), log: log,
		why: "not started yet", tick: time.Now(), brains: map[string]*Brain{}, boxes: map[*Box]bool{}, rest: map[int64]time.Duration{},
		print: ownPrint(), changed: make(chan struct{}), began: time.Now()}
	c.load()
	c.setPower()
	return c, nil
}

func ownPrint() string {
	path, err := os.Executable()
	if err != nil {
		return ""
	}
	data, err := os.ReadFile(path)
	if err != nil {
		return ""
	}
	sum := sha256.Sum256(data)
	return hex.EncodeToString(sum[:8])
}

func (c *Core) latched() bool {
	_, err := os.Stat(c.latch)
	return err == nil || !os.IsNotExist(err)
}

func (c *Core) note() object {
	data, err := os.ReadFile(c.latch)
	if err != nil {
		return object{}
	}
	o, err := parse(data)
	if err != nil {
		return object{}
	}
	return o
}

// load decides how to start: "run" only if everything proves it.
func (c *Core) load() {
	turns := c.log.open()
	for _, t := range turns {
		if e, ok := number(child(t, "data"), "epoch"); ok && e > c.state.epoch {
			c.state.epoch = e
		}
	}
	c.state.nonce = randomHex(16)
	switch {
	case c.log.problem != "":
		c.why = "The log is damaged: " + c.log.problem + "."
	case len(turns) == 0:
		c.why = "Never started. Two owners have to start it."
	default:
		last := turns[len(turns)-1]
		data := child(last, "data")
		if text(last, "kind") == "stop" || c.latched() {
			n := c.note()
			c.why = fmt.Sprintf("It was stopped before (%s: %s) and nobody has restarted it.", or(text(n, "who"), "a person"), or(text(n, "why"), "asked to stop"))
			c.state.stopID = or(text(data, "stop"), "earlier-stop")
			n["stop"], n["left"] = c.state.stopID, []string{} // whoever put the stop file there may be waiting to hear that it worked
			writeWhole(c.latch, canon(n))
		} else if payload := child(data, "payload"); payload == nil {
			c.why = "The last restart was not signed by two owners."
		} else if _, err := c.trust.check("restart", payload, data["sigs"], threshold); err != nil {
			c.why = "The last restart was not signed by two owners."
		} else {
			c.state.mode, c.state.nonce, c.why = Run, "", ""
		}
	}
	c.write("start", object{"mode": c.state.mode, "epoch": c.state.epoch, "why": c.why})
}

// write puts a line in the log. If that fails, everything stops: what cannot be recorded does not happen. Needs the lock.
func (c *Core) write(kind string, data object) bool {
	err := c.log.add(kind, data)
	if err == nil {
		return true
	}
	if c.state.stop(Kill, randomHex(8), randomHex(16)) {
		c.setPower()
		c.why, c.who = "The log is damaged: "+err.Error()+".", "stop service"
		c.latchOn(nil)
		go c.killAll()
	}
	return false
}

func (c *Core) latchOn(left []string) bool {
	n := object{"stop": c.state.stopID, "who": c.who, "why": c.why}
	if left != nil {
		n["left"] = left
	}
	return writeWhole(c.latch, canon(n)) == nil
}

func (c *Core) tell() {
	close(c.changed)
	c.changed = make(chan struct{})
}

// ---------------------------------------------------------------------------------------------- stopping

// flip is the switch itself. From the moment this holds the lock, no new action can start. Motors lose their power even before that.
func (c *Core) flip(level, who, why string) (changed bool, open int, saved bool) {
	if level == Kill {
		c.noPower.Store(true)
	}
	c.mu.Lock()
	defer c.mu.Unlock()
	return c.flipLocked(level, who, why)
}

func (c *Core) flipLocked(level, who, why string) (bool, int, bool) {
	changed := c.state.stop(level, randomHex(8), randomHex(16))
	c.setPower()
	open, saved := len(c.state.permits), true
	if changed {
		c.why, c.who = why, who
		saved = c.latchOn(nil)
		saved = c.write("stop", object{"level": level, "stop": c.state.stopID, "epoch": c.state.epoch, "who": who, "why": why, "open": open}) && saved
	}
	c.tell()
	return changed, open, saved
}

func (c *Core) stop(level, who, why string) object {
	t := time.Now()
	changed, open, saved := c.flip(level, who, why)
	left := []string{}
	if level == Kill {
		left = c.killAll()
	}
	forced, goingOn := c.drain(wait[level], level != Pause)
	if level == Finish {
		left = c.killAll()
	}
	left = append(left, c.powerOff()...)
	c.mu.Lock()
	defer c.mu.Unlock()
	return object{"ok": true, "mode": c.state.mode, "changed": changed, "open_at_stop": open, "forced": forced, "going_on": goingOn, "still_alive": left, "saved": saved,
		"ms": float64(time.Since(t).Microseconds()) / 1000}
}

// drain waits until no action is open. Whoever still holds one after that is ended; but a pause ends nobody, so there the
// action goes on to its end. A machine that moves gets the time it needs to brake. Returns how many were cut off, and how
// many go on.
func (c *Core) drain(limit time.Duration, force bool) (int, int) {
	c.mu.Lock()
	for n := range c.state.permits {
		limit = max(limit, c.rest[n])
	}
	end := time.Now().Add(limit)
	for len(c.state.permits) > 0 && time.Now().Before(end) {
		ch := c.changed
		c.mu.Unlock()
		select {
		case <-ch:
		case <-time.After(time.Until(end)):
		}
		c.mu.Lock()
	}
	if !force {
		defer c.mu.Unlock()
		return 0, len(c.state.permits)
	}
	stuck, links := map[string]bool{}, []*Brain{}
	for _, w := range c.state.permits {
		stuck[w] = true
	}
	for _, b := range c.brains {
		if stuck[b.id] {
			links = append(links, b)
		}
	}
	c.mu.Unlock()
	for _, b := range links {
		c.endBrain(b)
	}
	c.mu.Lock()
	defer c.mu.Unlock()
	n := 0
	for w := range stuck {
		n += c.state.void(w)
	}
	c.setPower()
	return n, len(c.state.permits)
}

// ---------------------------------------------------------------------------------------------- stop boxes

// setPower: the motors may stay on while things may run, and until an action is over that a softer stop lets finish. To be called
// with the lock after each change of the state.
func (c *Core) setPower() {
	c.power.Store(c.state.mode == Run || (c.state.mode == Pause || c.state.mode == Finish) && len(c.state.permits) > 0)
}

// mayHavePower is asked without the lock, because the lock is held while something is written to the disk, and a slow disk must
// not look like a dead computer. So a kill says it beforehand (noPower), and a lock that is never free means no.
func (c *Core) mayHavePower() bool {
	return !c.noPower.Load() && time.Since(c.began)-time.Duration(c.free.Load()) < stuck && c.power.Load()
}

// powerOff: after a stop, every box that was on has to say that its relays are open. Whoever does not is named.
func (c *Core) powerOff() []string {
	end := time.Now().Add(500 * time.Millisecond)
	c.mu.Lock()
	defer c.mu.Unlock()
	for {
		on := []string{}
		for b := range c.boxes {
			if b.on && !c.mayHavePower() {
				on = append(on, fmt.Sprintf("the motors behind the stop box '%s' (it has not said that they are off)", b.name))
			}
		}
		if len(on) == 0 || !time.Now().Before(end) {
			sortStrings(on)
			return on
		}
		ch := c.changed
		c.mu.Unlock()
		select {
		case <-ch:
		case <-time.After(time.Until(end)):
		}
		c.mu.Lock()
	}
}

func (c *Core) boxRequest(b *Box, m object) object {
	switch text(m, "op") {
	case "ask": // the box has asked a question that nobody can guess: the answer needs its key
		question, err := hex.DecodeString(text(m, "question"))
		if err != nil || len(question) == 0 {
			return no("bad request (no question)")
		}
		if !c.mayHavePower() {
			return no("the motors may not have power now")
		}
		h := hmac.New(sha256.New, b.key)
		h.Write(append([]byte("a"), question...))
		return object{"ok": true, "answer": hex.EncodeToString(h.Sum(nil))[:16]}
	case "says":
		c.mu.Lock()
		defer c.mu.Unlock()
		b.on, _ = m["on"].(bool) // it says so again every second, and after five silent seconds this line is closed
		c.boxes[b] = true        // a line on which it only asks does not count as a box
		if again, _ := m["again"].(bool); !again {
			c.write("box", object{"name": b.name, "says": cut(text(m, "text"), 120)})
		}
		c.tell()
		return object{"ok": true}
	default:
		return no("unknown request of a stop box")
	}
}

func (c *Core) endBrain(b *Brain) {
	c.mu.Lock()
	ts := make([]Target, 0, len(b.targets))
	for _, t := range b.targets {
		ts = append(ts, t)
	}
	c.mu.Unlock()
	for _, t := range ts {
		t.kill()
	}
	if b.proc != nil {
		b.proc.kill()
		waitDead(map[string]Target{"": *b.proc}, time.Second)
	}
}

func (c *Core) killAll() []string {
	c.mu.Lock()
	ts := map[string]Target{}
	for _, b := range c.brains {
		for n, t := range b.targets {
			ts[n] = t
		}
	}
	c.mu.Unlock()
	var all sync.WaitGroup
	for _, t := range ts {
		if onWindows || t.docker != "" {
			all.Add(1)
			go func() { defer all.Done(); t.kill() }()
		}
	}
	if !onWindows {
		for _, t := range ts {
			if t.docker == "" {
				t.kill()
			}
		}
	}
	all.Wait()
	return waitDead(ts, time.Second)
}

func (c *Core) lost(b *Brain, why string) {
	c.mu.Lock()
	if b.gone {
		c.mu.Unlock()
		return
	}
	b.gone = true
	c.mu.Unlock()
	c.flip(Kill, "stop service", fmt.Sprintf("Lost contact with the brain '%s': %s.", b.name, why))
	c.endBrain(b)
	c.mu.Lock()
	c.state.void(b.id)
	c.setPower()
	delete(c.brains, b.id)
	c.tell()
	c.mu.Unlock()
	c.killAll()
}

// stoodStill: if this program itself was frozen, the brains have given us up by now and ended their agents. A request that
// was waiting from before must not be permitted, so the first thing after waking up is a stop. Needs the lock.
func (c *Core) stoodStill() bool {
	now := time.Now()
	gap := now.Sub(c.tick)
	c.tick = now
	if gap <= deadAfter || len(c.brains) == 0 {
		c.free.Store(int64(time.Since(c.began)))
		return false
	}
	why := fmt.Sprintf("The stop service itself stood still for %.1f s.", gap.Seconds())
	if gap > time.Minute {
		why += " Maybe the computer was asleep."
	}
	c.flipLocked(Kill, "stop service", why)
	go c.killAll()
	return true
}

// stopFile is the second way to stop, without any connection: somebody put the file "STOPPED" there.
func (c *Core) stopFile() {
	c.mu.Lock()
	if c.state.mode == Kill || !c.latched() {
		c.mu.Unlock()
		return
	}
	n := c.note()
	ours := c.state.mode != Run && text(n, "stop") == c.state.stopID // from a pause that is still on
	c.mu.Unlock()
	if ours {
		return
	}
	done := c.stop(Kill, cut(or(text(n, "who"), "the stop file"), 80), cut(or(text(n, "why"), "asked to stop"), 300))
	c.mu.Lock()
	c.latchOn(done["still_alive"].([]string))
	c.mu.Unlock()
}

func (c *Core) watchOnce() {
	defer func() { // this watch must never end, and not knowing means stop
		if r := recover(); r != nil {
			c.flip(Kill, "stop service", fmt.Sprintf("The stop service had a problem (%v).", r))
			go c.killAll()
		}
	}()
	c.mu.Lock()
	still := c.stoodStill()
	c.mu.Unlock()
	if still {
		return
	}
	c.stopFile()
	c.mu.Lock()
	quiet := []*Brain{}
	for _, b := range c.brains {
		if time.Since(b.beat) > deadAfter {
			quiet = append(quiet, b)
		}
	}
	c.mu.Unlock()
	for _, b := range quiet {
		c.lost(b, fmt.Sprintf("no heartbeat for %.1f s", deadAfter.Seconds()))
	}
}

// checkLog reads the whole log again and compares. It stops everything if somebody changed it.
func (c *Core) checkLog() {
	c.mu.Lock()
	want := c.log.snapshot()
	c.mu.Unlock()
	if want == nil || !differs(want) {
		return
	}
	c.mu.Lock() // look once more while nobody can write, for example after a restart that began a new log in between
	now := c.log.snapshot()
	bad := now != nil && differs(now)
	if bad {
		c.log.problem = "the log was changed by something else"
		c.flipLocked(Kill, "stop service", "The log was changed by something else.")
	}
	c.mu.Unlock()
	if bad {
		c.killAll()
	}
}

// ---------------------------------------------------------------------------------------------- requests

func (c *Core) status() object {
	c.mu.Lock()
	defer c.mu.Unlock()
	brains := []any{}
	for _, b := range c.brains {
		names := make([]string, 0, len(b.targets))
		for n := range b.targets {
			names = append(names, n)
		}
		sortStrings(names)
		brains = append(brains, object{"name": b.name, "agents": names})
	}
	var problem any
	if c.log.problem != "" {
		problem = c.log.problem
	}
	boxes := []any{}
	for b := range c.boxes {
		boxes = append(boxes, object{"name": b.name, "on": b.on})
	}
	return object{"ok": true, "mode": c.state.mode, "epoch": c.state.epoch, "why": c.why, "who": c.who, "program": "go " + version, "print": c.print, "boxes": boxes,
		"open": len(c.state.permits), "log_lines": c.log.count,
		"log_head": c.log.head, "log_problem": problem, "pid": os.Getpid(), "brains": brains}
}

func (c *Core) challengeLocked() object {
	p := c.state.challenge()
	p["home"], p["why"], p["log"] = c.trust.home, c.why, or(c.log.problem, "good")
	return p
}

func no(why string) object { return object{"ok": false, "why": why} }

func (c *Core) restart(payload object, sigs any) object {
	c.mu.Lock()
	defer c.mu.Unlock()
	if c.state.mode == Run {
		return no("It is already running.")
	}
	if payload == nil || string(canon(payload)) != string(canon(c.challengeLocked())) {
		return no("These signatures are for a different stop.")
	}
	keys, err := c.trust.check("restart", payload, sigs, threshold)
	if err != nil {
		return no(err.Error())
	}
	if len(c.state.permits) > 0 {
		return no("An old action is still open.")
	}
	var aside any
	if c.log.problem != "" {
		if aside, err = c.log.setAside(); err != nil {
			return no("The damaged log could not be put away, so it stays stopped. Try again.")
		}
	}
	if c.log.count > longLog {
		if err := c.log.goOnInANewFile(); err != nil {
			return no("The long log could not be put away, so it stays stopped. Try again.")
		}
	}
	if !c.write("restart", object{"epoch": c.state.epoch + 1, "payload": payload, "sigs": sigs, "keys": keys}) {
		return no("The restart could not be recorded, so it did not happen.")
	}
	if err := patient(func() error { return os.Remove(c.latch) }); err != nil && !os.IsNotExist(err) {
		return no("The file " + c.latch + " cannot be removed, so it stays stopped.")
	}
	if !c.state.restart(true) {
		return no("The restart did not happen.")
	}
	c.noPower.Store(false)
	c.setPower()
	c.why, c.who = "", ""
	c.tell()
	return object{"ok": true, "mode": Run, "epoch": c.state.epoch, "old_log_kept_in": aside}
}

func (c *Core) brainRequest(b *Brain, m object) object {
	c.mu.Lock()
	defer c.mu.Unlock()
	refused := func() object { return object{"ok": false, "mode": c.state.mode, "why": c.why} }
	switch op := text(m, "op"); op {
	case "begin":
		if b.gone {
			return no("This brain was cut off.")
		}
		action := child(m, "action")
		if action == nil {
			return no("bad request (no action)")
		}
		seconds, known := asFloat(m["rest"])
		if m["rest"] != nil && !known {
			return no("bad request (rest)")
		}
		if time.Since(c.tick) > deadAfter {
			c.stoodStill()
		}
		n, ok := c.state.begin(b.id)
		if !ok {
			return refused()
		}
		data := object{"no": n, "brain": b.name}
		for k, v := range action {
			data[k] = v
		}
		if !c.write("act", data) {
			c.state.end(n, b.id)
			return refused()
		}
		for k := range c.rest {
			if _, open := c.state.permits[k]; !open {
				delete(c.rest, k)
			}
		}
		c.rest[n] = min(longRest, max(0, time.Duration(seconds*float64(time.Second))))
		return object{"ok": true, "no": n}
	case "end":
		n, ok := number(m, "no")
		if !ok {
			return no("bad request (no number)")
		}
		done := c.state.end(n, b.id)
		c.setPower()
		result := m["result"]
		if result == nil {
			result = ""
		}
		c.write("done", object{"no": n, "result": result})
		c.tell()
		return object{"ok": done, "mode": c.state.mode}
	case "note":
		data := child(m, "data")
		if data == nil || text(m, "kind") == "" {
			return no("bad request (no data)")
		}
		return object{"ok": c.write(text(m, "kind"), data), "mode": c.state.mode}
	case "target":
		if c.state.mode == Finish || c.state.mode == Kill || b.gone {
			return refused()
		}
		t, ok := readTarget(child(m, "target"))
		if !ok || text(m, "name") == "" {
			return no("bad request (no target)")
		}
		b.targets[text(m, "name")] = t
		return object{"ok": true}
	case "untarget":
		delete(b.targets, text(m, "name"))
		return object{"ok": true}
	default:
		return no("unknown request '" + op + "'")
	}
}

func (c *Core) answer(b *Brain, m object) object {
	switch op := text(m, "op"); {
	case op == "stop":
		level := text(m, "level")
		if _, known := wait[level]; !known {
			return no("The stop levels are: kill, finish, pause.")
		}
		who := cut(or(text(m, "who"), "a person"), 80)
		if b != nil {
			who = b.name
		}
		return c.stop(level, who, cut(or(text(m, "why"), "asked to stop"), 300))
	case op == "status":
		return c.status()
	case b != nil:
		return c.brainRequest(b, m)
	case op == "challenge":
		c.mu.Lock()
		defer c.mu.Unlock()
		return object{"ok": true, "payload": c.challengeLocked()}
	case op == "restart":
		return c.restart(child(m, "payload"), m["sigs"])
	default:
		return no("unknown request '" + op + "'")
	}
}

// ---------------------------------------------------------------------------------------------- connections

func readLine(r *bufio.Reader) (object, bool) {
	var line []byte
	for {
		part, err := r.ReadSlice('\n')
		line = append(line, part...)
		if err == nil {
			break
		}
		if err != bufio.ErrBufferFull || len(line) > maxLine {
			return nil, false
		}
	}
	o, err := parse(line)
	return o, err == nil
}

func (c *Core) serve(conn net.Conn) {
	defer conn.Close()
	r := bufio.NewReaderSize(conn, 65536)
	send := func(o object) bool {
		_, err := conn.Write(append(canon(o), '\n'))
		return err == nil
	}
	conn.SetDeadline(time.Now().Add(5 * time.Second))
	hello, ok := readLine(r)
	if !ok || !hmac.Equal([]byte(text(hello, "token")), []byte(c.token)) {
		send(no("wrong token"))
		return
	}
	if text(hello, "role") == "pulse" {
		c.pulse(conn, r, send, text(hello, "brain"))
		return
	}
	if text(hello, "role") == "box" {
		c.box(conn, r, send, cut(or(text(hello, "name"), "machine"), 60))
		return
	}
	conn.SetDeadline(time.Time{})
	var b *Brain
	if text(hello, "role") == "brain" {
		b = &Brain{id: randomHex(8), name: cut(or(text(hello, "name"), "brain"), 60), beat: time.Now(), targets: map[string]Target{}}
		if t, ok := readTarget(child(hello, "proc")); ok {
			b.proc = &t
		}
		c.mu.Lock()
		c.brains[b.id] = b
		c.write("brain", object{"name": b.name, "joined": true})
		mode := c.state.mode
		c.mu.Unlock()
		send(object{"ok": true, "brain": b.id, "mode": mode})
	} else {
		c.mu.Lock()
		mode := c.state.mode
		c.mu.Unlock()
		send(object{"ok": true, "mode": mode})
	}
	bye := false
	for {
		m, ok := readLine(r)
		if !ok {
			break
		}
		if text(m, "op") == "bye" {
			bye = true
			send(object{"ok": true})
			break
		}
		if !send(c.answer(b, m)) {
			break
		}
	}
	if b == nil {
		return
	}
	c.mu.Lock()
	gone, open := b.gone, false
	for _, w := range c.state.permits {
		open = open || w == b.id
	}
	quietly := bye && !open && !gone
	ts := map[string]Target{}
	if quietly {
		b.gone = true
		delete(c.brains, b.id)
		for n, t := range b.targets {
			ts[n] = t
		}
	}
	c.mu.Unlock()
	if quietly {
		for _, t := range ts {
			t.kill()
		}
	} else if !gone {
		c.lost(b, "the connection closed")
	}
}

func (c *Core) box(conn net.Conn, r *bufio.Reader, send func(object) bool, name string) {
	key, err := os.ReadFile(filepath.Join(c.home, "keys", "box.key"))
	if err != nil {
		send(no("There is no key for a stop box yet. Make one with: aibrain box key"))
		return
	}
	b := &Box{name: name, key: key}
	defer func() { // without us the box hears nothing, so it switches the motors off by itself
		c.mu.Lock()
		delete(c.boxes, b)
		if b.on {
			c.write("box", object{"name": name, "says": "contact lost while the motors were on"})
		}
		c.tell()
		c.mu.Unlock()
	}()
	if !send(object{"ok": true}) {
		return
	}
	for {
		conn.SetDeadline(time.Now().Add(5 * time.Second))
		m, ok := readLine(r)
		if !ok || !send(c.boxRequest(b, m)) {
			return
		}
	}
}

// pulse is the heartbeat. The brain beats, we answer with the current mode. Either side going quiet ends the agents.
func (c *Core) pulse(conn net.Conn, r *bufio.Reader, send func(object) bool, id string) {
	c.mu.Lock()
	b := c.brains[id]
	c.mu.Unlock()
	if b == nil {
		return
	}
	isGone := func() bool { c.mu.Lock(); defer c.mu.Unlock(); return b.gone }
	for !isGone() {
		conn.SetDeadline(time.Now().Add(5 * time.Second))
		if _, ok := readLine(r); !ok {
			break
		}
		c.mu.Lock()
		b.beat = time.Now()
		answer := object{"ok": true, "mode": c.state.mode, "why": c.why, "who": c.who}
		c.mu.Unlock()
		if !send(answer) {
			break
		}
	}
	if !isGone() {
		time.Sleep(50 * time.Millisecond) // a normal goodbye arrives on the other connection first
		if !isGone() {
			c.lost(b, "the heartbeat connection closed")
		}
	}
}

func verifyLog(home string) int {
	second, err1 := os.ReadFile(filepath.Join(home, "second_copy.txt"))
	key, err2 := os.ReadFile(filepath.Join(home, "keys", "log.key"))
	if err1 != nil || err2 != nil {
		fmt.Fprintln(os.Stderr, "There is no brain in", home)
		return 2
	}
	r := readLog(filepath.Join(home, "logs", "log.jsonl"), filepath.Join(strings.TrimSpace(string(second)), "heads.txt"), key)
	fmt.Println(string(canon(object{"lines": r.count, "head": r.head, "problem": r.problem})))
	if r.problem != "" {
		return 1
	}
	return 0
}

func run() int {
	home := flag.String("home", "", "the brain's own folder")
	showVersion := flag.Bool("version", false, "show the version and exit")
	verify := flag.Bool("verify", false, "check the current log and exit: 0 good, 1 damaged")
	flag.Parse()
	if *showVersion {
		fmt.Println("aibrain-core " + version)
		return 0
	}
	if *home == "" {
		if *home = os.Getenv("AIBRAIN_HOME"); *home == "" {
			h, _ := os.UserHomeDir()
			*home = filepath.Join(h, ".aibrain")
		}
	}
	if *verify {
		return verifyLog(*home)
	}
	os.MkdirAll(filepath.Join(*home, "run"), 0o700)
	lock, err := takeLock(filepath.Join(*home, "run", "core.lock")) // for as long as we live: two services must never share one log
	if err != nil {
		fmt.Fprintln(os.Stderr, "The stop service is already running.")
		return 3
	}
	defer lock.Close()
	c, err := newCore(*home)
	if err != nil {
		fmt.Fprintln(os.Stderr, "The stop service cannot start:", err)
		return 2
	}
	l, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		fmt.Fprintln(os.Stderr, "The stop service cannot start:", err)
		return 2
	}
	go func() {
		for range time.Tick(100 * time.Millisecond) {
			c.watchOnce()
		}
	}()
	go func() {
		for range time.Tick(fullCheck) {
			c.checkLog()
		}
	}()
	b, _ := born(os.Getpid())
	address := object{"port": l.Addr().(*net.TCPAddr).Port, "token": c.token, "kind": "pid", "pid": os.Getpid(), "born": b, "group": false}
	if err := writeWhole(filepath.Join(*home, "run", "core.json"), canon(address)); err != nil {
		fmt.Fprintln(os.Stderr, "The stop service cannot start:", err)
		return 2
	}
	asked := make(chan os.Signal, 1)
	signal.Notify(asked, syscall.SIGTERM, syscall.SIGINT)
	go func() {
		<-asked
		l.Close()
	}()
	for {
		conn, err := l.Accept()
		if err != nil {
			break
		}
		conn.(*net.TCPConn).SetNoDelay(true)
		go c.serve(conn)
	}
	c.killAll()
	c.mu.Lock()
	c.log.close()
	return 0
}

func main() { os.Exit(run()) }
