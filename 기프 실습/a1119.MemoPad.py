"""Chapter 11-1. 간단 메모장 : Text + Scrollbar + messagebox

학습 목표
  - Text 위젯의 위치 번호("1.0", END)와 insert / get / delete 를 익힌다.
  - Scrollbar 를 Text 와 서로 연결한다.
  - messagebox 의 showinfo / askyesno 로 사용자에게 알리고 확인을 받는다.
"""

# 1. 필요한 모듈 불러오기
import os
import tkinter as tk
from tkinter import messagebox


# 2. 메모장 클래스 정의
class MemoPad:
    
    def __init__(self, root, filename=None):
        self.root = root
        # 실행 위치와 상관없이 이 스크립트가 있는 폴더에 저장
        if filename is None:
            filename = os.path.join(os.path.dirname(os.path.abspath(__file__)), "memo.txt")
        self.filename = filename

        # 위에서 아래로 배치되는 순서대로 호출
        self.setwindow()     # 1) 창 설정
        self.maketext()      # 2) 상단: 텍스트 입력창 + 스크롤바
        self.makebuttons()   # 3) 중단: 기능 버튼 3개
        self.makestatus()    # 4) 하단: 상태 표시줄

    # ---------------------------------------------------------
    # [화면 구성] 창 및 위젯 생성 메서드 (화면 위 -> 아래 순서)
    # ---------------------------------------------------------
    def setwindow(self):
        self.root.title("간단 메모장")
        self.root.geometry("420x340")

    def maketext(self):
        frame = tk.Frame(self.root)
        frame.pack(fill="both", expand=True, padx=10, pady=10)

        scroll = tk.Scrollbar(frame)
        scroll.pack(side="right", fill="y")

        self.text = tk.Text(
            frame, width=48, height=12, wrap="word", yscrollcommand=scroll.set
        )
        self.text.pack(side="left", fill="both", expand=True)

        scroll.config(command=self.text.yview)

    def makebuttons(self):
        frame = tk.Frame(self.root)
        frame.pack()

        # 버튼이 배치된 왼쪽 -> 오른쪽 순서와 아래 콜백 함수 순서를 일치시킴
        tk.Button(frame, text="글자 수", width=8, command=self.count).pack(side="left", padx=4)
        tk.Button(frame, text="저장", width=8, command=self.save).pack(side="left", padx=4)
        tk.Button(frame, text="지우기", width=8, command=self.clear).pack(side="left", padx=4)

    def makestatus(self):
        self.status = tk.Label(self.root, text="준비", anchor="w", fg="navy")
        self.status.pack(fill="x", padx=12, pady=8)

    
    def getcontent(self):
        # Text 의 전체 내용을 문자열로 반환 (끝의 자동 줄바꿈 제외)
        return self.text.get("1.0", "end-1c")

    def count(self):
        # [글자 수] 버튼 동작
        content = self.getcontent()
        self.status.config(text=f"글자 수: {len(content)}")

    def save(self):
        # [저장] 버튼 동작
        content = self.getcontent()
        try:
            with open(self.filename, "w", encoding="utf-8") as f:
                f.write(content)
        except OSError as e:
            self.status.config(text="저장 실패")
            messagebox.showerror("저장 실패", f"저장하지 못했습니다.\n{e}")
            return
        self.status.config(text=f"저장했습니다: {self.filename}")
        messagebox.showinfo("저장", "저장했습니다.")

    def clear(self):
        # [지우기] 버튼 동작
        if self.getcontent() == "":
            self.status.config(text="지울 내용이 없습니다")
            return
        if messagebox.askyesno("확인", "모두 지울까요?"):
            self.text.delete("1.0", tk.END)
            self.status.config(text="지웠습니다")


# 3. 프로그램 시작점
def main():
    root = tk.Tk()
    app = MemoPad(root)
    root.mainloop()


if __name__ == "__main__":
    main()
