package main

// The whole behaviour is tested from outside, by the same tests as the Python version (AIBRAIN_TEST_CORE, see README.md).
// These are the few things that are easier to see from inside.

import (
	"encoding/json"
	"os/exec"
	"testing"
	"time"
)

func testCore(t *testing.T) *Core {
	log, err := newLog(t.TempDir(), t.TempDir(), []byte("key"))
	if err != nil {
		t.Fatal(err)
	}
	log.open()
	c := &Core{latch: t.TempDir() + "/STOPPED", state: newState(), log: log, brains: map[string]*Brain{}, boxes: map[*Box]bool{}, rest: map[int64]time.Duration{}, changed: make(chan struct{}), tick: time.Now(), began: time.Now()}
	c.state.mode = Run
	c.setPower()
	return c
}

func TestAPauseEndsNobody(t *testing.T) {
	if onWindows {
		t.Skip("uses sleep")
	}
	wait[Pause], wait[Kill] = 100*time.Millisecond, 100*time.Millisecond
	c := testCore(t)
	program := exec.Command("sleep", "30")
	if err := program.Start(); err != nil {
		t.Fatal(err)
	}
	over := make(chan error, 1)
	go func() { over <- program.Wait() }()
	b := &Brain{id: "1", name: "b", targets: map[string]Target{}, beat: time.Now()}
	born, _ := born(program.Process.Pid)
	b.targets["t"] = Target{pid: program.Process.Pid, born: born}
	c.brains["1"] = b
	if r := c.brainRequest(b, object{"op": "begin", "action": object{"tool": "long"}}); r["ok"] != true {
		t.Fatal(r)
	}
	r := c.stop(Pause, "x", "y")
	if r["forced"] != 0 || r["going_on"] != 1 {
		t.Fatal(string(canon(r)))
	}
	select {
	case <-over:
		t.Fatal("the pause has ended the program")
	default:
	}
	if r := c.brainRequest(b, object{"op": "begin", "action": object{}}); r["ok"] != false {
		t.Fatal("a new action began during the pause")
	}
	r = c.stop(Kill, "x", "y")
	if r["forced"] != 1 || r["going_on"] != 0 {
		t.Fatal(string(canon(r)))
	}
	select {
	case <-over:
	case <-time.After(2 * time.Second):
		t.Fatal("the stop has not ended the program")
	}
}

func TestTheMotorsHaveNoPowerAfterAStop(t *testing.T) {
	c := testCore(t)
	box, brain := &Box{name: "rover", key: []byte("k")}, &Brain{id: "1", name: "b", targets: map[string]Target{}, beat: time.Now()}
	c.boxes[box] = true
	c.brains["1"] = brain
	ask := func() bool { return c.boxRequest(box, object{"op": "ask", "question": "00ff"})["ok"] == true }
	if !ask() || c.boxRequest(box, object{"op": "ask", "question": "zz"})["ok"] == true {
		t.Fatal("only a real question gets an answer, and only while things may run")
	}
	c.brainRequest(brain, object{"op": "begin", "action": object{"tool": "drive"}})
	wait[Pause] = 50 * time.Millisecond
	if c.stop(Pause, "x", "y"); !ask() {
		t.Fatal("what a pause lets finish needs its power until then")
	}
	c.brainRequest(brain, object{"op": "end", "no": json.Number("1")})
	if ask() {
		t.Fatal("power during a pause, although nothing is open any more")
	}
	c.boxRequest(box, object{"op": "says", "on": true, "text": "motors on"})
	if left := c.stop(Kill, "x", "y")["still_alive"].([]string); len(left) != 1 || ask() {
		t.Fatal("a box that has not said that it is off has to be named", left)
	}
	c.boxRequest(box, object{"op": "says", "on": false, "text": "motors off"})
	if left := c.powerOff(); len(left) != 0 {
		t.Fatal(left)
	}
}

// The lock is held while something is written to the disk. The box must not wait for that, a stop must not either, and a lock that
// is never free again means off.
func TestASlowDiskDoesNotLookLikeADeadComputer(t *testing.T) {
	c, box := testCore(t), &Box{name: "rover", key: []byte("k")}
	ask := func() bool { return c.boxRequest(box, object{"op": "ask", "question": "00ff"})["ok"] == true }
	c.mu.Lock() // a slow write
	from := time.Now()
	if !ask() || time.Since(from) > 50*time.Millisecond {
		t.Fatal("the box had to wait for the lock")
	}
	done := make(chan bool)
	go func() { c.stop(Kill, "x", "y"); done <- true }()
	time.Sleep(50 * time.Millisecond)
	if c.state.mode != Run || ask() {
		t.Fatal("a stop has to take the power away before it gets the lock")
	}
	c.noPower.Store(false)
	time.Sleep(stuck)
	if ask() {
		t.Fatal("right answers from a service whose lock is never free")
	}
	c.mu.Unlock()
	<-done
	c.free.Store(int64(time.Since(c.began)))
	if c.state.mode != Kill || ask() {
		t.Fatal("power after a stop")
	}
}

func TestOneTextForEveryValue(t *testing.T) {
	in := `{"b": [1, 1.50, true, null], "a": "\u00e9\n\u0001\"", "\ud83d\ude00": {}}`
	o, err := parse([]byte(in))
	if err != nil {
		t.Fatal(err)
	}
	if got, want := string(canon(o)), "{\"a\":\"\u00e9\\n\\u0001\\\"\",\"b\":[1,1.50,true,null],\"\U0001F600\":{}}"; got != want {
		t.Fatalf("got %s, want %s", got, want)
	}
}
