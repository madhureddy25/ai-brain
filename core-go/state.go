package main

// The stop logic, on its own, line by line the same as stopstate.py:
//   P1  no action is permitted unless the mode is "run"
//   P2  a stop can get stricter, never softer; only a restart goes back to "run"
//   P3  a restart needs enough valid signatures over this stop's own code, and works once
//   P4  a restart is impossible while an old action is still open

const (
	Run    = "run"
	Pause  = "pause"
	Finish = "finish"
	Kill   = "kill"
)

var rank = map[string]int{Run: 0, Pause: 1, Finish: 2, Kill: 3}

type State struct {
	epoch   int64
	mode    string
	stopID  string
	nonce   string
	permits map[int64]string // open actions: number -> who
	last    int64
}

func newState() *State {
	return &State{mode: Kill, stopID: "never-started", permits: map[int64]string{}}
}

func (s *State) begin(who string) (int64, bool) {
	if s.mode != Run {
		return 0, false
	}
	s.last++
	s.permits[s.last] = who
	return s.last, true
}

func (s *State) end(number int64, who string) bool {
	if w, open := s.permits[number]; !open || w != who {
		return false
	}
	delete(s.permits, number)
	return true
}

func (s *State) void(who string) int {
	n := 0
	for number, w := range s.permits {
		if w == who {
			delete(s.permits, number)
			n++
		}
	}
	return n
}

func (s *State) stop(level, stopID, nonce string) bool {
	if level == Run || rank[level] <= rank[s.mode] {
		return false
	}
	if s.mode == Run {
		s.stopID = stopID
	}
	s.mode, s.nonce = level, nonce
	return true
}

func (s *State) challenge() object {
	return object{"do": "restart", "epoch": s.epoch + 1, "stop": s.stopID, "code": s.nonce}
}

func (s *State) restart(signaturesOK bool) bool {
	if s.mode == Run || len(s.permits) > 0 || !signaturesOK {
		return false
	}
	s.epoch++
	s.mode, s.stopID, s.nonce = Run, "", ""
	return true
}
