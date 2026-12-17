// pcache: 파일이 page cache 에 얼마나 남아 있는지 세고(mincore), 원하면 비운다(fadvise DONTNEED).
// kind 노드 이미지에 fincore 가 없어서 만든 작은 도구다. 표준 라이브러리만 쓴다. Linux 전용.
// 사용: pcache stat  <glob>             "남은바이트 전체바이트" 한 줄
//       pcache evict <glob>             비운 뒤 stat 과 같은 한 줄
//       pcache loop  evict|watch <glob> 2초마다 "T <유닉스초> <남은바이트> <전체바이트>" (evict 는 매번 비운 뒤 센다)
//       pcache each  <쉬는초> <glob>     폴더별로 센다. 한 바퀴마다 폴더당 "D <유닉스초> <남은바이트> <전체바이트> <폴더 수정시각> <폴더>",
//                                       끝에 "E <시작> <끝> <폴더 수>" 를 찍고 <쉬는초> 만큼 쉰다. 비우지 않는다
package main

import (
	"bufio"
	"fmt"
	"os"
	"path/filepath"
	"strconv"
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

// each: glob 에 걸린 파일을 폴더별로 묶어 센다. 폴더 하나가 snapshot 하나다.
func each(glob string, w *bufio.Writer) {
	now := func() float64 { return float64(time.Now().UnixMilli()) / 1000 }
	t0 := now()
	files, _ := filepath.Glob(glob)
	n := 0
	for i := 0; i < len(files); {
		dir := filepath.Dir(files[i])
		var res, size int64
		for ; i < len(files) && filepath.Dir(files[i]) == dir; i++ { // Glob 결과는 정렬돼 있어 같은 폴더가 이어진다
			r, s := one(files[i], false)
			res += r
			size += s
		}
		if size == 0 {
			continue
		}
		var mt int64
		if st, err := os.Stat(dir); err == nil {
			mt = st.ModTime().Unix()
		}
		fmt.Fprintf(w, "D %.3f %d %d %d %s\n", now(), res, size, mt, dir)
		n++
	}
	fmt.Fprintf(w, "E %.3f %.3f %d\n", t0, now(), n)
	w.Flush()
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
	case len(a) == 4 && a[1] == "each":
		gap, err := strconv.Atoi(a[2])
		if err != nil || gap < 1 {
			fmt.Fprintln(os.Stderr, "pcache each: <쉬는초> 는 1 이상의 정수")
			os.Exit(2)
		}
		w := bufio.NewWriter(os.Stdout)
		for {
			each(a[3], w)
			time.Sleep(time.Duration(gap) * time.Second)
		}
	default:
		fmt.Fprintln(os.Stderr, "usage: pcache stat|evict <glob> | pcache loop evict|watch <glob> | pcache each <sec> <glob>")
		os.Exit(2)
	}
}
