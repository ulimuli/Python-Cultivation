"""Fresh-process playthrough measurements; never touches save slots or preferences.

Example: python -u benchmark_playthrough.py model --settlements 3000 --density 1
Results and profiles go in performance_results/. GUI mode opens its own window.
"""
import argparse
import cProfile
import ctypes
from ctypes import wintypes
import gc
import io
import json
import os
from pathlib import Path
import platform
import pstats
import statistics
import sys
import tempfile
import time
from datetime import datetime,timezone
from types import SimpleNamespace


class Memory(ctypes.Structure):
    _fields_=[('cb',wintypes.DWORD),('PageFaultCount',wintypes.DWORD)]+[
        (name,ctypes.c_size_t) for name in ('PeakWorkingSetSize','WorkingSetSize',
        'QuotaPeakPagedPoolUsage','QuotaPagedPoolUsage','QuotaPeakNonPagedPoolUsage',
        'QuotaNonPagedPoolUsage','PagefileUsage','PeakPagefileUsage','PrivateUsage')]


def memory():
    if sys.platform!='win32':return {}
    data=Memory();data.cb=ctypes.sizeof(data)
    kernel=ctypes.windll.kernel32;kernel.GetCurrentProcess.restype=wintypes.HANDLE
    read=ctypes.windll.psapi.GetProcessMemoryInfo
    read.argtypes=(wintypes.HANDLE,ctypes.POINTER(Memory),wintypes.DWORD)
    read.restype=wintypes.BOOL
    if not read(kernel.GetCurrentProcess(),ctypes.byref(data),data.cb):
        raise ctypes.WinError()
    return {name:round(getattr(data,field)/2**20,2) for name,field in
            (('rss_mib','WorkingSetSize'),('peak_rss_mib','PeakWorkingSetSize'),('private_mib','PrivateUsage'))}


def machine():
    result=dict(python=sys.version,platform=platform.platform(),logical_cpus=os.cpu_count())
    if sys.platform=='win32':
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,r'HARDWARE\DESCRIPTION\System\CentralProcessor\0') as key:
            result['cpu']=winreg.QueryValueEx(key,'ProcessorNameString')[0]
        class Status(ctypes.Structure):
            _fields_=[('length',wintypes.DWORD),('load',wintypes.DWORD)]+[(n,ctypes.c_ulonglong) for n in
                ('total_physical','available_physical','total_page','available_page','total_virtual','available_virtual','extended')]
        status=Status();status.length=ctypes.sizeof(status)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
        result.update(ram_gib=round(status.total_physical/2**30,2),available_ram_gib=round(status.available_physical/2**30,2))
    return result


class Report:
    def __init__(self,args):
        self.args=args;self.rows=[]
        self.path=Path(args.output);self.path.parent.mkdir(exist_ok=True,parents=True)
        self.data=dict(started_utc=datetime.now(timezone.utc).isoformat(),machine=machine(),arguments=vars(args),measurements=self.rows)
        self.write()

    def write(self):
        self.path.write_text(json.dumps(self.data,indent=2),encoding='utf-8')

    def measure(self,name,call,repeat=1,**details):
        samples=[];cpu=[];result=None
        for _ in range(repeat):
            start=time.perf_counter();clock=time.process_time()
            try:result=call()
            except Exception as exc:
                self.rows.append(dict(operation=name,error=repr(exc),
                    failed_after_ms=round((time.perf_counter()-start)*1000,3),memory=memory(),**details))
                self.write();raise
            samples.append((time.perf_counter()-start)*1000);cpu.append((time.process_time()-clock)*1000)
        row=dict(operation=name,samples_ms=[round(v,3) for v in samples],
                 median_ms=round(statistics.median(samples),3),max_ms=round(max(samples),3),
                 mean_cpu_ms=round(statistics.mean(cpu),3),memory=memory(),**details)
        self.rows.append(row);self.write();print(json.dumps(row),flush=True)
        return result

    def profile(self,name,call):
        profiler=cProfile.Profile();start=time.perf_counter()
        profiler.enable();call();profiler.disable()
        stats=pstats.Stats(profiler)
        rows=[]
        for (file,line,function),(primitive,calls,own,cumulative,_) in stats.stats.items():
            if Path(file).name in ('benchmark_playthrough.py',):continue
            rows.append(dict(file=Path(file).name,line=line,function=function,calls=calls,
                             own_ms=round(own*1000,3),cumulative_ms=round(cumulative*1000,3)))
        result=dict(elapsed_ms=round((time.perf_counter()-start)*1000,3),
                    cumulative=sorted(rows,key=lambda r:-r['cumulative_ms'])[:35],
                    self_time=sorted(rows,key=lambda r:-r['own_ms'])[:25])
        self.data.setdefault('profiles',{})[name]=result;self.write()
        output=io.StringIO();pstats.Stats(profiler,stream=output).strip_dirs().sort_stats('cumulative').print_stats(28)
        print(name+' PROFILE\n'+output.getvalue(),flush=True)


def prepare(report):
    imports=time.perf_counter()
    from world_loading import build_new_game
    from world_options import WorldOptions
    # Import renderer/model dependencies before measuring world creation.
    from main import Game
    report.data['module_import_ms']=round((time.perf_counter()-imports)*1000,3)
    args=report.args
    began=time.perf_counter()
    def progress(message):
        row=dict(message=message,ms=round((time.perf_counter()-began)*1000,3))
        report.data.setdefault('preparation_stages',[]).append(row)
        report.write();print('STAGE '+json.dumps(row),flush=True)
    return report.measure('prepare_world',lambda:build_new_game('Performance benchmark',seed=args.seed,
        options=WorldOptions(args.settlements,args.density,args.world_size,args.world_size),progress=progress))


def describe(report,game):
    markets=[t['market'] for entries in game.loc_sys.tiles_col.values() for t in entries]
    report.data['world']=dict(settlements=len(markets),residents=sum(m.population.total for m in markets),
        cohorts=sum(len(m.population.cohorts) for m in markets),gu_bands=sum(len(m.resident_gu.bands) for m in markets),
        routes=len(game.loc_sys.caravans.routes),cities=len(game.loc_sys.caravans.hubs),memory=memory())
    report.write();print('WORLD '+json.dumps(report.data['world']),flush=True)
    return markets


def model(report):
    game=prepare(report);markets=describe(report,game);network=game.loc_sys.caravans
    def advance(days):
        target=network.day+days
        game.loc_sys.economy_time=target*86400
        network.advance(target)
        assert all(m.last_day==m.population.day==m.resident_gu.day==target for m in markets)
        assert all(record['last_day']==target for record in game.gu.state['markets'].values())
    report.measure('same_day_poll',lambda:network.advance(network.day),repeat=30)
    for day in range(report.args.days):
        report.measure('world_day_'+str(day+1),lambda:advance(1))
    if report.args.skip_days:
        report.measure('world_skip_'+str(report.args.skip_days)+'_days',lambda:advance(report.args.skip_days))
    report.data['post_simulation']=dict(day=network.day,caravans=len(network.shipments),
        active_missions=sum(len(v['tasks']) for v in game.teams.villages.values()),memory=memory())
    largest=max(markets,key=lambda m:m.population.total)
    report.measure('resident_page_50',lambda:largest.population.page(max(0,largest.population.total-50)),repeat=5)
    if report.args.profile:
        report.profile('world_day',lambda:advance(1))
    if report.args.save:
        from saves import capture,read_save,write_save
        from world_loading import build_loaded_game
        game.map_mode=SimpleNamespace(get=lambda:'Terrain');game.map_goods=SimpleNamespace(get=lambda:'All goods')
        game.output=SimpleNamespace(get=lambda *args:'')
        snapshot=report.measure('save_snapshot_main_thread',lambda:capture(game))
        bad=[dict(id=s['id'],escort_pay=s['escort_pay'],fee=s['fee'],guard_rank=s['guard_rank'])
             for s in network.shipments.values() if not (type(s['escort_pay']) is int and 0<=s['escort_pay']<=10000)]
        report.data['save_escort_pay_checks']=dict(invalid_count=len(bad),examples=bad[:3])
        report.write()
        with tempfile.TemporaryDirectory(prefix='performance-',dir=report.path.parent) as temporary:
            path=Path(temporary)/'benchmark.json'
            report.measure('save_validate_compress_atomic_write',lambda:write_save(path,snapshot))
            report.data['save_bytes']=path.stat().st_size;report.write()
            del snapshot;gc.collect()
            loaded=report.measure('save_read_decode_validate',lambda:read_save(path))
            report.data['loaded_settlements']=len(loaded['tribes']);del loaded;gc.collect()
            # Free the original graph before constructing the restored world.
            del largest,markets,network,advance,game;gc.collect()
            restored=report.measure('load_complete_world',lambda:build_loaded_game(path,ui_only=True))
            report.data['restored_settlements']=len(restored[0].loc_sys.tiles_col)
            del restored;gc.collect()
    report.write()


def gui(report):
    import tkinter as tk
    from dataclasses import replace
    from map_ui_test_support import wait_for_map
    from save_jobs import release_finished_ui,_retired_ui
    from app_settings import load_settings
    from ui_theme import configure_dpi
    configure_dpi()
    game=prepare(report);describe(report,game)
    root=tk.Tk();root.withdraw();errors=[];beats=[];running=True
    root.report_callback_exception=lambda *args:errors.append(repr(args))
    def pump(seconds=.15):
        end=time.monotonic()+seconds
        while time.monotonic()<end:root.update();time.sleep(.001)
    def heartbeat():
        if running:beats.append(time.perf_counter());root.after(10,heartbeat)
    def local_ready():
        view=game.loc_sys.village_view
        return view is not None and view._ground is not None and view.canvas.winfo_ismapped()
    def wait_local():
        end=time.monotonic()+60
        while time.monotonic()<end:
            root.update()
            if local_ready():return
            time.sleep(.001)
        raise TimeoutError('Location map did not settle')
    def ready_world():
        wait_for_map(game,timeout=60)
        end=time.monotonic()+60
        while game.map._raster_pending or game.map._preview_pending:
            if time.monotonic()>end:raise TimeoutError('Canvas did not settle')
            root.update();time.sleep(.001)
        root.update_idletasks()
    try:
        report.measure('attach_ui',lambda:game.window(False,root=root,prepared=True))
        settings,_=load_settings(Path(__file__).parent/'saves'/'settings.json')
        game.apply_display_settings(replace(settings,world=game.display_settings.world,window_mode='Windowed'))
        root.geometry(f'{report.args.width}x{report.args.height}+0+0');root.deiconify()
        report.measure('first_visible_world_frame',ready_world);pump(.25)
        report.data['display']=dict(requested=[report.args.width,report.args.height],
            actual=[root.winfo_width(),root.winfo_height()],screen=[root.winfo_screenwidth(),root.winfo_screenheight()])
        root.after(10,heartbeat)
        def idle(name):
            start=time.perf_counter();cpu=time.process_time();first=len(beats);pump(2)
            seconds=time.perf_counter()-start;stamps=beats[first:]
            gaps=[(b-a)*1000 for a,b in zip(stamps,stamps[1:])]
            report.data.setdefault('idle',{})[name]=dict(seconds=round(seconds,3),
                process_cpu_seconds=round(time.process_time()-cpu,4),
                one_core_percent=round((time.process_time()-cpu)/seconds*100,2),
                heartbeat_median_ms=round(statistics.median(gaps),3) if gaps else None,
                heartbeat_max_ms=round(max(gaps,default=0),3))
            report.write()
        idle('paused_world_map')
        if report.args.save:
            from unittest.mock import patch
            game.save_path=report.path.parent/'temporary_world.json'
            began=time.perf_counter();first_beat=len(beats);save_errors=[]
            with patch('main.messagebox.showerror',side_effect=lambda *args,**kwargs:save_errors.append(str(args))):
                report.measure('save_foreground_capture_and_queue',lambda:game.save_game(background=True))
                future=getattr(game,'_save_future',None)
                if future is not None:
                    while not future.done():root.update();time.sleep(.002)
                    try:future.result()
                    except Exception as exc:save_errors.append(repr(exc))
                pump(.15)
            stamps=beats[first_beat:]
            gaps=[(b-a)*1000 for a,b in zip([began]+stamps,stamps+[time.perf_counter()])]
            report.data['background_save']=dict(total_ms=round((time.perf_counter()-began)*1000,3),
                max_heartbeat_gap_ms=round(max(gaps,default=0),3),errors=save_errors,
                path=str(game.save_path),bytes=game.save_path.stat().st_size if game.save_path.exists() else 0,memory=memory())
            report.write()
        def world_action(name,action):
            started=time.perf_counter();action();callback=(time.perf_counter()-started)*1000
            report.measure(name,ready_world,callback_ms=round(callback,3))
        world_action('world_zoom_out_cold',lambda:game.map_zoom.set_level(3,(400,250),deferred=True))
        for i in range(5):world_action('world_pan_'+str(i+1),lambda:game.pan_map(0,8,deferred=True))
        for i in range(4):world_action('world_zoom_'+str(i+1),lambda:game.map_zoom.set_level(4 if game.map_zoom.level==3 else 3,(400,250),deferred=True))
        world_action('world_fit_all',lambda:game.map_zoom.set_level(game.map_min_zoom_level(game.map_zoom.minimum),deferred=True))
        for mode in ('Production','Tribes','Regions','Terrain'):
            if mode not in game.mode_picker.cget('values'):continue
            world_action('world_layer_'+mode,lambda mode=mode:(game.map_mode.set(mode),game.change_map_mode()))
        for name,view in (('character',game.show_character),('aperture',game.show_aperture),
                          ('groups',game.show_teams),('missions',game.show_missions),('inventory',game.inventory),('settings',game.show_settings)):
            def open_panel(view=view):view();root.update()
            report.measure('open_'+name,open_panel,repeat=3)
            game.close_overlay();pump(.05)
        report.measure('stats_unchanged',game.refresh_stats,repeat=100)
        report.measure('open_location_map',lambda:(game.loc(),wait_local()))
        pump(.2);view=game.loc_sys.village_view
        report.data['local']=dict(residents=view.life.population.total,scale=view.scale,field_markers=len(view.pins))
        idle('paused_location_map')
        for i in range(4):report.measure('local_pan_'+str(i+1),lambda:(view.pan(0,3),wait_local()))
        for i in range(4):report.measure('local_zoom_'+str(i+1),lambda i=i:(view.zoom(-1 if i%2==0 else 1),wait_local()))
        report.measure('local_marker_update',view._draw_dynamic,repeat=100)
        # Measure UI responsiveness as well as total time for an actual world day.
        game.shell.show_world();ready_world();game.hours=[2]*24;game.loc_sys.dtp=game.hours
        game.academy['status']='Legacy';game.display_settings=replace(game.display_settings,pause_on_gu=False)
        for name,seconds in (('advance_1_second',1),('advance_1_hour',3600)):
            report.measure(name,lambda seconds=seconds:game.dtime(seconds,stop_for_gu=False,stop_for_contract=False))
        before=game.loc_sys.economy_time;started=time.perf_counter();start_beat=len(beats)
        game.request_time(86400)
        while game.time_busy():root.update();time.sleep(.001)
        duration=(time.perf_counter()-started)*1000
        phase=beats[start_beat:];gaps=[(b-a)*1000 for a,b in zip([started]+phase,phase+[time.perf_counter()])]
        report.data['cooperative_world_day']=dict(ms=round(duration,3),elapsed_game_seconds=game.loc_sys.economy_time-before,
            heartbeat_count=len(phase),max_heartbeat_gap_ms=round(max(gaps,default=0),3))
        if report.args.profile:
            report.profile('world_pan_main_thread',lambda:(game.pan_map(0,8,deferred=True),ready_world()))
            report.profile('local_map_open_main_thread',lambda:(game.loc(),wait_local()))
        report.data['callback_errors']=errors
        report.data['final_memory']=memory();report.write()
        assert not errors,errors
    finally:
        running=False
        game.close_time_jobs();game.close_save_jobs();game.close_map_render()
        local=game.loc_sys
        if local.village_view is not None:local.village_view.close()
        root.destroy()
        for future,owner in tuple(_retired_ui):future.result(timeout=60)
        release_finished_ui();gc.collect()


def load(report):
    from saves import read_save
    from world_loading import build_loaded_game
    from unittest.mock import patch
    path=Path(report.args.input)
    def observed_read(*args,**kwargs):
        data=report.measure('save_read_decode_validate',lambda:read_save(*args,**kwargs))
        report.data['saved_settlements']=len(data['tribes']);return data
    report.data['save_bytes']=path.stat().st_size
    with patch('saves.read_save',side_effect=observed_read):
        restored=report.measure('load_complete_world',lambda:build_loaded_game(path,ui_only=True))
    describe(report,restored[0]);report.write()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=('model','gui','load'))
    parser.add_argument('--input',default='performance_results/temporary_world.json')
    parser.add_argument('--settlements',type=int,default=100)
    parser.add_argument('--density',type=int,default=1)
    parser.add_argument('--world-size',type=int,default=64000)
    parser.add_argument('--seed',type=int,default=184)
    parser.add_argument('--days',type=int,default=3)
    parser.add_argument('--skip-days',type=int,default=0)
    parser.add_argument('--save',action='store_true')
    parser.add_argument('--profile',action='store_true')
    parser.add_argument('--width',type=int,default=1920)
    parser.add_argument('--height',type=int,default=1080)
    parser.add_argument('--output',default='performance_results/playthrough.json')
    args=parser.parse_args();report=Report(args)
    try:
        dict(model=model,gui=gui,load=load)[args.mode](report)
        report.data['completed']=True;report.write()
    except BaseException as exc:
        report.data['error']=repr(exc);report.write();raise


if __name__=='__main__':main()
