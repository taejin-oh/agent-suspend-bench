// pcache: 파일이 page cache 에 얼마나 남아 있는지 세고(mincore), 원하면 비운다(fadvise DONTNEED).
// kind 노드 이미지에 fincore 가 없어서 만든 작은 도구다. 표준 라이브러리만 쓴다. Linux 전용.
// 사용: pcache stat  <glob>             "남은바이트 전체바이트" 한 줄
//       pcache evict <glob>             비운 뒤 stat 과 같은 한 줄
//       pcache loop  evict|watch <glob> 2초마다 "T <유닉스초> <남은바이트> <전체바이트>" (evict 는 매번 비운 뒤 센다)
package main

import (
	"fmt"
	"os"
	"path/filepath"
	"syscall"
	"time"
	"unsafe"
)

const fadvDontNeed = 4

func one(path string, evict bool) (res, size int64) {
	f, err := os.Open(path)
	if err != nil {
		return 0, 0
	}
	defer f.Close()
	st, err := f.Stat()
	if err != nil || !st.Mode().IsRegular() || st.Size() == 0 {
		return 0, 0
	}
	size = st.Size()
	if evict {
		// 아직 디스크에 안 나간 페이지는 버릴 수 없으므로 먼저 내보낸다.
		syscall.Fdatasync(int(f.Fd()))
		syscall.Syscall6(syscall.SYS_FADVISE64, f.Fd(), 0, 0, fadvDontNeed, 0, 0)
	}
	m, err := syscall.Mmap(int(f.Fd()), 0, int(size), syscall.PROT_READ, syscall.MAP_SHARED)
	if err != nil {
		return 0, size
	}
	defer syscall.Munmap(m)
	page := int64(os.Getpagesize())
	vec := make([]byte, (size+page-1)/page)
	if _, _, e := syscall.Syscall(syscall.SYS_MINCORE, uintptr(unsafe.Pointer(&m[0])), uintptr(size), uintptr(unsafe.Pointer(&vec[0]))); e != 0 {
		return 0, size
	}
	for _, v := range vec {
		if v&1 == 1 {
			res += page
		}
	}
	if res > size {
		res = size
	}
	return res, size
}

func all(glob string, evict bool) (res, size int64) {
	files, _ := filepath.Glob(glob)
	for _, p := range files {
		r, s := one(p, evict)
		res += r
		size += s
	}
	return
}

func main() {
	a := os.Args
	switch {
	case len(a) == 3 && (a[1] == "stat" || a[1] == "evict"):
		r, s := all(a[2], a[1] == "evict")
		fmt.Println(r, s)
	case len(a) == 4 && a[1] == "loop" && (a[2] == "evict" || a[2] == "watch"):
		for {
			r, s := all(a[3], a[2] == "evict")
			fmt.Println("T", time.Now().Unix(), r, s)
			time.Sleep(2 * time.Second)
		}
	default:
		fmt.Fprintln(os.Stderr, "usage: pcache stat|evict <glob> | pcache loop evict|watch <glob>")
		os.Exit(2)
	}
}
