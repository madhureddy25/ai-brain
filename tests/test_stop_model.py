"""Walks through every state the real stop logic can reach in a small world: two brains, up to three starts, up to three
open actions, all stop levels, right and wrong and replayed restarts, in every possible order."""
import copy

from aibrain.stopstate import FINISH, KILL, PAUSE, RANK, RUN, StopState


def key(s, old):
    return (s.mode, s.epoch, tuple(sorted(s.permits.items())), s.last, s.nonce, frozenset(map(str, old)))


def steps(s, old):
    """Every possible next event. `old` holds restart papers that were signed earlier, for replay."""
    for who in "ab":
        if s.last < 3:
            yield ("begin", who)
        for n in s.permits:
            yield ("end", who, n)
        yield ("void", who)
    for level in (PAUSE, FINISH, KILL):
        yield ("stop", level)
    if s.epoch < 3:
        yield ("restart", "good", None)
        yield ("restart", "unsigned", None)
    for p in old:
        yield ("restart", "replay", p)


def test_every_reachable_state_keeps_the_four_promises():
    first = StopState(nonce="n0")
    todo, seen, moves = [(first, ())], {key(first, ())}, 0
    while todo:
        s, old = todo.pop()
        for e in steps(s, old):
            moves += 1
            t, papers = copy.deepcopy(s), old
            if e[0] == "begin":
                n = t.begin(e[1])
                assert (n is not None) == (s.mode == RUN), "P1: permitted only while running"
            elif e[0] == "end":
                assert t.end(e[2], e[1]) == (s.permits[e[2]] == e[1])
            elif e[0] == "void":
                t.void(e[1])
                assert e[1] not in t.permits.values()
            elif e[0] == "stop":
                changed = t.stop(e[1], f"s{t.last}", f"n{t.epoch}-{e[1]}-{t.last}")
                assert RANK[t.mode] >= RANK[s.mode], "P2: a stop never gets softer"
                assert changed == (RANK[e[1]] > RANK[s.mode])
                assert t.nonce != s.nonce or not changed, "P3: a new code at every step"
            else:
                paper = e[2] or t.challenge()
                ok = t.restart(paper, e[1] != "unsigned")
                if e[1] == "good":
                    assert ok == (s.mode != RUN and not s.permits), "P4: not while an old action is open"
                    papers = tuple({str(p): p for p in (*old, paper)}.values())
                elif e[1] == "unsigned":
                    assert not ok, "P3: signatures are needed"
                elif ok:
                    assert paper == s.challenge(), "P3: only the paper for this very stop works"
                if ok:
                    assert t.epoch == s.epoch + 1 and t.mode == RUN
            assert t.mode == s.mode or t.mode != RUN or e[0] == "restart", "P2: only a restart leads back to run"
            k = key(t, papers)
            if k not in seen:
                seen.add(k)
                todo.append((t, papers))
    assert len(seen) > 2000 and moves > 20000
    print(f"{len(seen)} states, {moves} transitions")


def test_a_used_restart_paper_never_works_again():
    s = StopState(nonce="a")
    paper = s.challenge()
    assert s.restart(paper, True) and not s.restart(paper, True)
    s.stop(KILL, "x", "b")
    assert not s.restart(paper, True)


def test_paper_signed_for_a_pause_does_not_undo_a_kill():
    s = StopState(nonce="a")
    s.restart(s.challenge(), True)
    s.stop(PAUSE, "x", "p")
    paper = s.challenge()
    s.stop(KILL, "y", "k")
    assert not s.restart(paper, True)
