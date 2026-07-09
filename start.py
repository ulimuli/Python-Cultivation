import time
import tkinter as tk
class Starting():

    def __init__(self,parent):
        self.parent = parent

    def starting_screen(self):
        print(123)
        self.canvas = tk.Canvas(self.parent, height=490, width=700, highlightthickness=0)
        self.canvas.place(x=0, y=0)

        self.parent.bind("<Escape>", lambda e: self.close_inv())
        exit_btn = tk.Button(self.canvas, text="X", command=lambda: self.close_inv())
        exit_btn.place(x=650, y=2)

    def close_inv(self):
        self.canvas.grab_release()
        self.canvas.destroy()
        self.parent.focus_set()