package main

// The chained log, byte for byte the same format as chainlog.py: every line carries the hash of the line before it, and a
// second file, best on another device, carries every hash again with a code made with a key that agents never see.

import (
	"bytes"
	"crypto/hmac"
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"hash"
	"io"
	"os"
	"path/filepath"
	"strings"
	"time"
)

const first = "0000000000000000000000000000000000000000000000000000000000000000"

var important = map[string]bool{"start": true, "stop": true, "restart": true, "problem": true, "goes-on": true, "tamper": true}

func nowISO() string { return time.Now().UTC().Format("2006-01-02T15:04:05.000-07:00") }

func mac(key []byte, n int64, digest string) string {
	h := hmac.New(sha256.New, key)
	fmt.Fprintf(h, "%d %s", n, digest)
	return hex.EncodeToString(h.Sum(nil))[:32]
}

func hashOf(rec object) string {
	return sha(canon(object{"n": rec["n"], "t": rec["t"], "kind": rec["kind"], "data": rec["data"], "prev": rec["prev"]}))
}

type checked struct {
	count   int64
	head    string
	problem string
	turns   []object // the lines about stops and restarts
}

func readLog(path, second string, key []byte) checked {
	out := checked{head: first}
	read := func(p string) ([]byte, error) {
		data, err := os.ReadFile(p)
		if os.IsNotExist(err) {
			return nil, nil
		}
		return data, err
	}
	a, err1 := read(path)
	b, err2 := read(second)
	if err1 != nil || err2 != nil {
		out.problem = "cannot be read"
		return out
	}
	if len(a) > 0 && a[len(a)-1] != '\n' || len(b) > 0 && b[len(b)-1] != '\n' {
		out.problem = "the last line is cut off"
		return out
	}
	split := func(d []byte) [][]byte {
		if len(d) == 0 {
			return nil
		}
		return bytes.Split(d[:len(d)-1], []byte("\n"))
	}
	lines, heads := split(a), split(b)
	for i, line := range lines {
		n := int64(i + 1)
		rec, err := parse(line)
		good := err == nil && len(rec) == 6 && bytes.Equal(canon(rec), line)
		if good {
			got, isNumber := number(rec, "n")
			good = isNumber && got == n && text(rec, "prev") == out.head && text(rec, "hash") == hashOf(rec) && rec["data"] != nil && text(rec, "kind") != ""
		}
		if !good {
			out.problem = fmt.Sprintf("line %d was changed, moved, added or removed", n)
			return out
		}
		digest := text(rec, "hash")
		if i >= len(heads) || !hmac.Equal(heads[i], []byte(fmt.Sprintf("%d %s %s", n, digest, mac(key, n, digest)))) {
			out.problem = fmt.Sprintf("line %d does not match the second copy", n)
			return out
		}
		out.head, out.count = digest, n
		if k := text(rec, "kind"); k == "stop" || k == "restart" {
			out.turns = append(out.turns, rec)
		}
	}
	if len(heads) > len(lines) {
		out.problem = fmt.Sprintf("%d line(s) are missing at the end", len(heads)-len(lines))
	}
	return out
}

type Log struct {
	paths   [2]string
	key     []byte
	count   int64
	head    string
	problem string
	files   [2]*os.File
	reader  *os.File
	seen    [2]look
	sizes   [2]int64
	sums    [2]hash.Hash
	last    []byte
	synced  time.Time
}

func newLog(folder, second string, key []byte) (*Log, error) {
	for _, d := range []string{folder, second} {
		if err := os.MkdirAll(d, 0o700); err != nil {
			return nil, err
		}
	}
	return &Log{paths: [2]string{filepath.Join(folder, "log.jsonl"), filepath.Join(second, "heads.txt")}, key: key, head: first, synced: time.Now()}, nil
}

func (l *Log) open() []object {
	c := readLog(l.paths[0], l.paths[1], l.key)
	l.count, l.head, l.problem = c.count, c.head, c.problem
	if l.problem == "" {
		if err := l.attach(); err != nil {
			l.problem = "the log cannot be opened"
		}
	}
	return c.turns
}

func (l *Log) attach() error {
	for i, p := range l.paths {
		f, err := os.OpenFile(p, os.O_WRONLY|os.O_CREATE|os.O_APPEND, 0o600)
		if err != nil {
			return err
		}
		l.files[i] = f
		whole, err := os.ReadFile(p)
		if err != nil {
			return err
		}
		l.sums[i], l.sizes[i] = sha256.New(), int64(len(whole))
		l.sums[i].Write(whole)
		if i == 0 {
			l.last = nil
			if len(whole) > 0 {
				l.last = append([]byte{}, whole[bytes.LastIndexByte(whole[:len(whole)-1], '\n')+1:]...)
			}
		}
	}
	var err error
	if l.reader, err = os.Open(l.paths[0]); err != nil {
		return err
	}
	return l.remember()
}

func (l *Log) remember() error {
	for i, p := range l.paths {
		s, err := lookAt(p)
		if err != nil {
			return err
		}
		l.seen[i] = s
	}
	return nil
}

func (l *Log) untouched() bool {
	for i, p := range l.paths {
		if s, err := lookAt(p); err != nil || s != l.seen[i] {
			return false
		}
	}
	got := make([]byte, len(l.last)+1)
	n, err := l.reader.ReadAt(got, max(0, l.sizes[0]-int64(len(l.last))))
	return (err == nil || err == io.EOF) && bytes.Equal(got[:n], l.last)
}

// add writes one line. If the files changed since our last line, nothing is written and everything must stop.
func (l *Log) add(kind string, data object) error {
	if l.problem != "" {
		return fmt.Errorf("%s", l.problem)
	}
	fail := func(why string) error {
		l.problem = why
		return fmt.Errorf("%s", why)
	}
	if l.files[0] == nil || l.files[1] == nil {
		return fail("the log cannot be written")
	}
	if !l.untouched() {
		return fail("the log was changed by something else")
	}
	rec := object{"n": l.count + 1, "t": nowISO(), "kind": kind, "data": data, "prev": l.head}
	digest := hashOf(rec)
	rec["hash"] = digest
	parts := [2][]byte{append(canon(rec), '\n'), []byte(fmt.Sprintf("%d %s %s\n", l.count+1, digest, mac(l.key, l.count+1, digest)))}
	for i, part := range parts {
		if n, err := l.files[i].Write(part); err != nil || n != len(part) {
			return fail("the log cannot be written")
		}
		l.sums[i].Write(part)
		l.sizes[i] += int64(len(part))
	}
	l.last = parts[0]
	if important[kind] || time.Since(l.synced) > time.Second {
		for _, f := range l.files {
			if err := f.Sync(); err != nil {
				return fail("the log cannot be written")
			}
		}
		l.synced = time.Now()
	}
	if err := l.remember(); err != nil {
		return fail("the log cannot be read")
	}
	l.count, l.head = l.count+1, digest
	return nil
}

type snapshot struct {
	path string
	size int64
	want string
}

func (l *Log) snapshot() []snapshot {
	if l.problem != "" {
		return nil
	}
	out := make([]snapshot, 0, 2)
	for i, p := range l.paths {
		out = append(out, snapshot{p, l.sizes[i], hex.EncodeToString(l.sums[i].Sum(nil))})
	}
	return out
}

// differs reads both files completely. It finds an edit that kept the size and the time, too.
func differs(s []snapshot) bool {
	for _, x := range s {
		f, err := os.Open(x.path)
		if err != nil {
			return true
		}
		h := sha256.New()
		n, err := io.CopyN(h, f, x.size)
		f.Close()
		if err != nil && err != io.EOF || n != x.size || hex.EncodeToString(h.Sum(nil)) != x.want {
			return true
		}
	}
	return false
}

func (l *Log) putAway(word string) (string, error) {
	l.close()
	now := time.Now()
	name := fmt.Sprintf("%s-%s-%06d", word, now.Format("20060102-150405"), now.Nanosecond()/1000)
	for _, p := range l.paths {
		if _, err := os.Stat(p); err != nil {
			continue
		}
		to := filepath.Join(filepath.Dir(p), name)
		if err := os.MkdirAll(to, 0o700); err != nil {
			return "", err
		}
		if err := patient(func() error { return os.Rename(p, filepath.Join(to, filepath.Base(p))) }); err != nil {
			return "", err
		}
	}
	l.count, l.head = 0, first
	return name, l.attach()
}

// setAside keeps the damaged files as evidence and starts a new log that says so.
func (l *Log) setAside() (string, error) {
	name, err := l.putAway("broken")
	if err != nil {
		return "", err
	}
	old := l.problem
	l.problem = ""
	return name, l.add("problem", object{"what": old, "kept_in": name})
}

func (l *Log) goOnInANewFile() error {
	lines, head := l.count, l.head
	name, err := l.putAway("until")
	if err != nil {
		return err
	}
	return l.add("goes-on", object{"from": name, "lines": lines, "head": head})
}

func (l *Log) close() {
	for i, f := range l.files {
		if f != nil {
			f.Sync()
			f.Close()
			l.files[i] = nil
		}
	}
	if l.reader != nil {
		l.reader.Close()
		l.reader = nil
	}
}

func writeWhole(path string, data []byte) error {
	tmp := filepath.Join(filepath.Dir(path), fmt.Sprintf(".%s.%d.%d.tmp", filepath.Base(path), os.Getpid(), time.Now().UnixNano()))
	f, err := os.OpenFile(tmp, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0o600)
	if err != nil {
		return err
	}
	_, err = f.Write(data)
	if err == nil {
		err = f.Sync()
	}
	if e := f.Close(); err == nil {
		err = e
	}
	if err == nil {
		err = patient(func() error { return os.Rename(tmp, path) })
	}
	if err != nil {
		os.Remove(tmp)
	}
	return err
}

// patient tries again for a second: on Windows another program may hold a file for a moment.
func patient(work func() error) error {
	var err error
	for i := 0; i <= 50; i++ {
		if err = work(); err == nil || !onWindows || !os.IsPermission(err) && !strings.Contains(err.Error(), "used by another process") {
			return err
		}
		time.Sleep(20 * time.Millisecond)
	}
	return err
}

func sortStrings(s []string) {
	for i := 1; i < len(s); i++ {
		for j := i; j > 0 && s[j] < s[j-1]; j-- {
			s[j], s[j-1] = s[j-1], s[j]
		}
	}
}
