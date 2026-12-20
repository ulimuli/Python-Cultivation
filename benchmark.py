"""Run with python benchmark.py; timings vary by computer."""
import contextlib
import io
import subprocess
import time
import tkinter as tk
from Time import Timming
from main import Game

def elapsed(call, repeat):
    start=time.perf_counter()
    for _ in range(repeat): call()
    return (time.perf_counter()-start)*1000/repeat

if __name__ == '__main__':
    baseline={}
    exec(subprocess.check_output(['git','show','HEAD:Time.py'],text=True),baseline)
    args=(8,100,0,1,1,0,1,1,103,[0]*8+[1]*8+[3]*8)
    with contextlib.redirect_stdout(io.StringIO()):
        old=elapsed(lambda: baseline['Timming'](*args).dtime(1800),100)
        new=elapsed(lambda: Timming(*args).dtime(1800),100)
        long=elapsed(lambda: Timming(*args).time(18000),100)
    g=Game(); g.window(False); g.root.withdraw()
    try:
        lines=g.current_map.display_map()
        def full_redraw():
            g.map.config(state='normal'); g.map.delete('1.0','end')
            for line in lines:
                for ch in line: g.map.insert('end',ch,ch)
                g.map.insert('end','\n')
            g.map.config(state='disabled')
        full=elapsed(full_redraw,3)
        r,c=g.current_map.player_pos
        incremental=elapsed(lambda: g.render_map((r,c-1)),100)
    finally:
        g.root.destroy()
    print(f'30-minute clock advance: original {old:.3f} ms; revised {new:.3f} ms')
    print(f'50-year clock advance: revised {long:.3f} ms')
    print(f'Map drawing: full character redraw {full:.3f} ms; two-cell update {incremental:.3f} ms')
