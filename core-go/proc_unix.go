//go:build !windows

package main

import (
	"bytes"
	"os"
	"strconv"
	"syscall"
)

const onWindows = false

type look struct {
	size         int64
	mtime, ctime syscall.Timespec
	inode        uint64
}

func lookAt(path string) (look, error) {
	var s syscall.Stat_t
	if err := syscall.Stat(path, &s); err != nil {
		return look{}, err
	}
	return look{s.Size, s.Mtim, s.Ctim, s.Ino}, nil
}

// born is the start time of a running process, so that a recycled process number is never killed by mistake.
func born(pid int) (string, bool) {
	data, err := os.ReadFile("/proc/" + strconv.Itoa(pid) + "/stat")
	if err != nil {
		return "", false
	}
	i := bytes.LastIndexByte(data, ')')
	f := bytes.Fields(data[i+1:])
	if i < 0 || len(f) < 20 || f[0][0] == 'Z' || f[0][0] == 'X' {
		return "", false
	}
	return string(f[19]), true
}

func killNow(pid int, group bool) {
	if group {
		pid = -pid
	}
	syscall.Kill(pid, syscall.SIGKILL)
}

func takeLock(path string) (*os.File, error) {
	f, err := os.OpenFile(path, os.O_RDWR|os.O_CREATE|os.O_APPEND, 0o600)
	if err != nil {
		return nil, err
	}
	if err := syscall.Flock(int(f.Fd()), syscall.LOCK_EX|syscall.LOCK_NB); err != nil {
		f.Close()
		return nil, err
	}
	return f, nil
}
