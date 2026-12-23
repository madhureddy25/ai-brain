//go:build windows

package main

// Written and compiled, but never run on Windows by the maker. See docs/WINDOWS.md.

import (
	"os"
	"os/exec"
	"strconv"
	"syscall"
	"unsafe"
)

const onWindows = true

type look struct{ size int64 } // Windows updates the times of an open file late, which would look like an edit

func lookAt(path string) (look, error) {
	s, err := os.Stat(path)
	if err != nil {
		return look{}, err
	}
	return look{s.Size()}, nil
}

func born(pid int) (string, bool) {
	const see, wait, stillRunning = 0x1000, 0x100000, 0x102
	h, err := syscall.OpenProcess(see|wait, false, uint32(pid))
	if err == syscall.ERROR_ACCESS_DENIED {
		return "?", true // it runs, but we may not look
	}
	if err != nil {
		return "", false
	}
	defer syscall.CloseHandle(h)
	if r, err := syscall.WaitForSingleObject(h, 0); err != nil || r != stillRunning {
		return "", false
	}
	var made, ended, kernel, user syscall.Filetime
	if err := syscall.GetProcessTimes(h, &made, &ended, &kernel, &user); err != nil {
		return "?", true
	}
	return strconv.FormatUint(uint64(made.HighDateTime)<<32|uint64(made.LowDateTime), 10), true
}

func killNow(pid int, _ bool) {
	cmd := exec.Command("taskkill", "/F", "/T", "/PID", strconv.Itoa(pid))
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true}
	cmd.Run()
}

var lockFileEx = syscall.NewLazyDLL("kernel32.dll").NewProc("LockFileEx")

// takeLock locks the first byte, the same one that Python's msvcrt.locking takes.
func takeLock(path string) (*os.File, error) {
	f, err := os.OpenFile(path, os.O_RDWR|os.O_CREATE, 0o600)
	if err != nil {
		return nil, err
	}
	const exclusive, atOnce = 2, 1
	var where syscall.Overlapped
	if r, _, err := lockFileEx.Call(f.Fd(), exclusive|atOnce, 0, 1, 0, uintptr(unsafe.Pointer(&where))); r == 0 {
		f.Close()
		return nil, err
	}
	return f, nil
}
