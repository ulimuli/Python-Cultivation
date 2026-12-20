"""Mission notices and housing inspection above the unchanged local ground.

This module reads the existing mission/population ledgers.  Showing or hiding a
pin never refreshes the board, accepts a contract, changes a resident or ticks
the world clock.  The controller revalidates a clicked contract before acting.
"""
from collections import Counter
import math
import tkinter as tk
import weakref

from village_missions import coordinate_for_place, mission_sites


class VillageMapOverlays:
    COLORS = {'Available':'#dfbd6b', 'Your contract':'#fff0a5',
              'Group at work':'#80d7dd'}
    PIN_TAG = '_village_missions'
    ROUTE_TAG = '_village_mission_routes'
    HINT_TAG = '_village_overlay_tip'
    CLUSTER_DISTANCE = 19

    def __init__(self, local):
        self.local = local
        self._view_ref = None
        self._hits = ()
        self._bound_views = weakref.WeakSet()

    @property
    def hits(self):
        """Current screen pins, each retaining its complete contract ID set."""
        return self._hits

    def _enabled(self):
        value = getattr(self.local,'map_missions',True)
        return bool(value.get() if hasattr(value,'get') else value)

    def _matches(self,view):
        return self._view_ref is not None and self._view_ref() is view

    def clear(self,view):
        tk.Canvas.delete(view.canvas,self.PIN_TAG)
        tk.Canvas.delete(view.canvas,self.ROUTE_TAG)
        tk.Canvas.delete(view.canvas,self.HINT_TAG)
        if self._matches(view):
            self._hits = ()
            self._view_ref = None

    def _leave(self,event):
        tk.Canvas.delete(event.widget,self.HINT_TAG)

    @staticmethod
    def _place_pin(view,anchor,radius,placed):
        """Keep both the service signs and the mission pins independently usable."""
        rectangles = (tuple(getattr(view,'hit_rects',{}).values())
                      +tuple(getattr(view,'_office_clusters',{}).values())
                      +tuple(getattr(view,'_worksite_hit_rects',{}).values()))
        width,height = view.canvas.winfo_width(),view.canvas.winfo_height()
        clearance = radius+4
        def clamp(x,y):
            return max(clearance,min(width-clearance,x)),max(clearance,min(height-clearance,y))
        def free(x,y):
            for x0,y0,x1,y1 in rectangles:
                if math.hypot(x-max(x0,min(x1,x)),y-max(y0,min(y1,y)))<=clearance:
                    return False
            return all(math.hypot(x-other['x'],y-other['y'])>clearance+other['radius']+3 for other in placed)
        offsets = [(7,-10),(-16,-16),(-20,0),(0,24),(24,-24),(-24,-24),(32,0),(-32,0),(0,-36),(0,36)]
        for distance in (48,64,80,96,128,160):
            offsets.extend((dx,dy) for dx,dy in ((0,-distance),(-distance,0),(distance,0),(0,distance),
                (-distance,-distance),(distance,-distance),(-distance,distance),(distance,distance)))
        for dx,dy in offsets:
            point = clamp(anchor[0]+dx,anchor[1]+dy)
            if free(*point): return point
        # Tiny or unusually busy viewports can need a gap farther from the
        # source. A stem retains its real address; no destination is moved.
        for y in range(math.ceil(clearance),max(math.ceil(clearance)+1,height-math.ceil(clearance)),max(16,math.ceil(clearance*2))):
            for x in range(math.ceil(clearance),max(math.ceil(clearance)+1,width-math.ceil(clearance)),max(16,math.ceil(clearance*2))):
                if free(x,y): return x,y
        # There may be no free pixel in a very small hidden canvas. Omit that
        # optional pin until resize; never cover a service's only click target.
        return None

    @staticmethod
    def _color(sites):
        # A player contract remains conspicuous if several notices share a
        # gate; otherwise active resident groups take precedence over notices.
        status = ('Your contract' if any(site.status=='Your contract' for site in sites)
                  else 'Group at work' if any(site.status=='Group at work' for site in sites)
                  else 'Available')
        return VillageMapOverlays.COLORS[status]

    def draw(self,view):
        self.clear(view)
        if getattr(view,'layout',None) is None or getattr(view,'tribe',None) is None:
            return
        if not self._enabled(): return
        if view not in self._bound_views:
            view.canvas.bind('<Leave>',self._leave,add='+')
            self._bound_views.add(view)
        self._view_ref = weakref.ref(view)
        self._draw_routes(view)
        visible = []
        for site in mission_sites(self.local,view.tribe,view.layout):
            if site.coord is None: continue  # A caravan away is not a fake local party.
            point = view.world_to_pixel(site.coord)
            if point is not None:
                x,y = point
                visible.append((site,x+7,y-10,x,y))
        # Spatial buckets bound neighbor checks for the board's many notices.
        # Clusters preserve every authoritative contract ID, without sampling.
        clusters,buckets = [],{}
        distance = self.CLUSTER_DISTANCE
        for site,x,y,anchor_x,anchor_y in visible:
            bx,by = math.floor(x/distance),math.floor(y/distance)
            options = []
            for dx in (-1,0,1):
                for dy in (-1,0,1):
                    for index in buckets.get((bx+dx,by+dy),()):
                        cluster = clusters[index]
                        separation = math.hypot(x-cluster['x'],y-cluster['y'])
                        if separation<distance: options.append((separation,index))
            if options:
                _,index = min(options)
                clusters[index]['sites'].append(site)
                clusters[index]['anchors'].append((anchor_x,anchor_y))
            else:
                index = len(clusters)
                clusters.append({'x':x,'y':y,'sites':[site], 'anchors':[(anchor_x,anchor_y)]})
                buckets.setdefault((bx,by),[]).append(index)
        hits = []
        for cluster in clusters:
            sites = tuple(cluster['sites']); count = len(sites)
            radius = 6 if count==1 else max(8,3*len(str(count))+3)
            point = self._place_pin(view,cluster['anchors'][0],radius,hits)
            if point is None: continue
            x,y = point
            color = self._color(sites)
            tags = ('_markers',self.PIN_TAG)
            # A stem points at the real terrain coordinate. Near notices share
            # a compact pin, with one short stem to each distinct anchor.
            for anchor_x,anchor_y in dict.fromkeys(cluster['anchors']):
                tk.Canvas.create_line(view.canvas,anchor_x,anchor_y,x,y+3,fill=color,width=1,tags=tags)
            tk.Canvas.create_oval(view.canvas,x-radius,y-radius,x+radius,y+radius,
                fill='#243127',outline=color,width=2,tags=tags)
            tk.Canvas.create_text(view.canvas,x,y,text='!' if count==1 else str(count),
                font=('Courier New',8,'bold'),fill=color,tags=tags)
            hits.append({'x':x,'y':y,'radius':radius,'count':count,'sites':sites,
                         'ids':tuple(site.id for site in sites), 'color':color})
        self._hits = tuple(hits)
        tk.Canvas.tag_raise(view.canvas,self.PIN_TAG)

    @staticmethod
    def _clip_segment(start,end,width,height):
        """Liang–Barsky clipping prevents huge virtual coordinates entering Tk."""
        x,y = start; dx,dy = end[0]-x,end[1]-y
        low,high = 0.,1.
        for p,q in ((-dx,x),(dx,width-x),(-dy,y),(dy,height-y)):
            if p==0:
                if q<0: return None
                continue
            ratio = q/p
            if p<0: low = max(low,ratio)
            else: high = min(high,ratio)
            if low>high: return None
        return x+low*dx,y+low*dy,x+high*dx,y+high*dy

    def _draw_routes(self,view):
        paths = {}
        source = getattr(self.local,'village_scene',None)
        scene = source(view.tribe) if source else None
        life = (scene[1] if isinstance(scene,tuple) else getattr(scene,'life',None)) if scene else getattr(view,'life',None)
        for row in getattr(life,'assignments',()):
            route = tuple(row.get('route',()))
            if not row.get('walking') or len(route)<2: continue
            canonical = min(route,tuple(reversed(route)))
            paths.setdefault(canonical,(route,'#526b5a','npc'))
            if len(paths)>=12: break
        local = self.local
        if getattr(local,'ttt',0)>0 and getattr(local,'ch_col',None)==view.tribe['name']:
            current = getattr(local,'cur_plc',None) if getattr(local,'cur_col',None)==view.tribe['name'] else None
            target = getattr(local,'ch_plc',None)
            origin_site,target_site = view.layout.landmark(current),view.layout.landmark(target)
            origin = coordinate_for_place(current) or (origin_site.entrance if origin_site is not None else view.layout.entry)
            destination = coordinate_for_place(target) or (target_site.entrance if target_site is not None else view.layout.entry)
            route = tuple(view.layout.route(origin,destination))
            if len(route)>1:
                paths[min(route,tuple(reversed(route)))] = route,'#9d8d5a','player'
        if not paths: return
        top,left,_,_ = view.bounds
        inset_x,inset_y = view.canvas._inset()
        width,height = view.canvas.winfo_width(),view.canvas.winfo_height()
        def project(coord):
            return (inset_x+(coord[1]-left+.5)*view.canvas.cell_width/view.scale,
                    inset_y+(coord[0]-top+.5)*view.canvas.cell_height/view.scale)
        for route,color,kind in paths.values():
            for start,end in zip(route,route[1:]):
                clipped = self._clip_segment(project(start),project(end),width,height)
                if clipped is not None:
                    tk.Canvas.create_line(view.canvas,*clipped,fill=color,width=1,dash=(3,5),
                        tags=('_markers',self.ROUTE_TAG,self.ROUTE_TAG+'_'+kind))
        # Native marker groups also rise during asynchronous terrain previews.
        # Their relative order keeps these quiet guides underneath the dots.
        marker_items = getattr(view.canvas,'_marker_items',{})
        foreground = set(tk.Canvas.find_withtag(view.canvas,'_village_people'))
        foreground.update(tk.Canvas.find_withtag(view.canvas,'_village_labels'))
        foreground.update(pair[0] for pair in marker_items.values())
        first = next((item for item in tk.Canvas.find_all(view.canvas) if item in foreground),None)
        if first is not None:
            tk.Canvas.tag_lower(view.canvas,self.ROUTE_TAG,first)

    def _hit(self,view,event):
        if not self._enabled() or not self._matches(view): return None
        candidates = ((math.hypot(event.x-hit['x'],event.y-hit['y']),hit) for hit in self._hits)
        return min((row for row in candidates if row[0]<=row[1]['radius']+3),
                   key=lambda row:row[0],default=(0,None))[1]

    @staticmethod
    def _coord(view,event):
        callback = getattr(view,'_coord',None)
        if callback is not None: return callback(event)
        if view.bounds is None: return None
        top,left,bottom,right = view.bounds
        inset_x,inset_y = view.canvas._inset()
        row = math.floor(top+(event.y-inset_y)/view.canvas.cell_height*view.scale)
        col = math.floor(left+(event.x-inset_x)/view.canvas.cell_width*view.scale)
        return (row,col) if top<=row<bottom and left<=col<right else None

    def _housing(self,view,event):
        layout = getattr(view,'layout',None)
        coord = self._coord(view,event)
        callback = getattr(layout,'housing_at',None)
        return callback(coord) if coord is not None and callback else None

    def _worksite(self,view,event):
        layout = getattr(view,'layout',None)
        coord = self._coord(view,event)
        site = layout.site_at(coord) if layout is not None and coord is not None else None
        return site if site is not None and site.kind not in ('home','quarters','office') else None

    def pin_click(self,view,event):
        """Only a drawn mission pin can intercept an office/resident click."""
        hit = self._hit(view,event)
        if hit is not None:
            if hit['count']==1:
                self.local.show_local_mission(hit['ids'][0])
            else:
                self.local.show_local_missions(hit['ids'])
            return True
        return False

    def click(self,view,event):
        if self.pin_click(view,event): return True
        housing = self._housing(view,event)
        if housing is not None:
            self.local.show_local_housing(housing)
            return True
        site = self._worksite(view,event)
        callback = getattr(self.local,'show_local_worksite',None)
        if site is not None and callback:
            callback(site)
            return True
        return False

    def _hint(self,view,event,text):
        hover = getattr(view,'hover',None)
        if hover is not None: hover.set(text)
        x = max(10,min(event.x+12,view.canvas.winfo_width()-10))
        y = max(20,min(event.y-12,view.canvas.winfo_height()-10))
        anchor = 'se' if event.x>view.canvas.winfo_width()/2 else 'sw'
        item = tk.Canvas.create_text(view.canvas,x,y,text=text,anchor=anchor,
            font=('Courier New',8),fill='#eeebcf',tags=(self.HINT_TAG,))
        bounds = tk.Canvas.bbox(view.canvas,item)
        background = tk.Canvas.create_rectangle(view.canvas,bounds[0]-3,bounds[1]-2,bounds[2]+3,bounds[3]+2,
            fill='#17201b',outline='#6d8270',tags=(self.HINT_TAG,))
        tk.Canvas.tag_lower(view.canvas,background,item)

    def pin_hover(self,view,event):
        """Mission pins are above residents/labels; house hints are not."""
        tk.Canvas.delete(view.canvas,self.HINT_TAG)
        hit = self._hit(view,event)
        if hit is not None:
            if hit['count']==1:
                site = hit['sites'][0]
                stage = getattr(site,'stage','')
                text = f'{site.status}: {site.title}'+(f' · {stage}' if stage else '')+' · click for contract'
            else:
                counts = Counter(site.status for site in hit['sites'])
                text = f"{hit['count']:,} missions · "+' · '.join(f'{count:,} {status.lower()}' for status,count in sorted(counts.items()))
            self._hint(view,event,text)
            view.canvas.configure(cursor='hand2')
            return True
        return False

    def hover(self,view,event):
        if self.pin_hover(view,event): return True
        housing = self._housing(view,event)
        if housing is not None:
            occupied = housing.get('occupants')
            beds = f"{occupied:,}/{housing['capacity']:,} residents" if occupied is not None else f"{housing['capacity']:,} beds"
            self._hint(view,event,f"{housing['name']} · {beds} · click to inspect housing")
            view.canvas.configure(cursor='hand2')
            return True
        site = self._worksite(view,event)
        if site is not None:
            self._hint(view,event,f'{site.name} · click to inspect jobs and workers')
            view.canvas.configure(cursor='hand2')
            return True
        return False
