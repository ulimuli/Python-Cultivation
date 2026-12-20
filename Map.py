from pathlib import Path

# Numeric terrain, d/s/o/a biomes and C/N/S/E/W regional walls.
# Terrain changes travel speed; the outer border is outside the playable world.
from geography import TRAVEL_HOURS


class Map:
    def __init__(self):
        self.terrain = []
        self.player_pos = None
        self.impassable = set()

    def load_map(self, filename="Main_Map.txt"):
        with open(Path(__file__).parent / filename, "r", encoding="utf-8") as f:
            lines = [ln.rstrip("\n") for ln in f.readlines()]

        self.terrain = []
        self.player_pos = None

        for r, line in enumerate(lines):
            row = []
            for c, ch in enumerate(line):
                if ch in {'9', '*'}:
                    # store underlying terrain as '0' by default,
                    # and record player position
                    row.append('0')
                    self.player_pos = (r, c)
                else:
                    # Historic passages become ordinary mountain/water tiles.
                    row.append({'7': '3', '8': '5'}.get(ch, ch))
            self.terrain.append(row)
        if not self.terrain or not self.terrain[0] or any(len(row) != len(self.terrain[0]) for row in self.terrain):
            raise ValueError("Map must be a nonempty rectangle.")
        if self.player_pos is None:
            raise ValueError("Map must contain a player marker (9 or *).")
        return self.terrain

    def get_player_terrain(self):
        """Return the numeric/letter terrain character under the player."""
        if self.player_pos is None:
            return 0
        r, c = self.player_pos
        return self.terrain[r][c]


    def can_move_to(self, r, c):
        """Allow all recognized terrain inside the world's outer border."""
        if r <= 0 or r >= len(self.terrain)-1:
            return False
        if c <= 0 or c >= len(self.terrain[r])-1:
            return False
        return self.terrain[r][c] in TRAVEL_HOURS

    def move_player(self, direction):
        """
        Move the player one tile in direction.
        direction: one of 'up', 'down', 'left', 'right'
        Returns True if move succeeded, False otherwise.
        """
        if self.player_pos is None:
            raise RuntimeError("Player position unknown. Did you call load_map()?")

        dirs = {
            'up': (-1, 0),
            'down': (1, 0),
            'left': (0, -1),
            'right': (0, 1)
        }
        if direction not in dirs:
            raise ValueError("direction must be 'up','down','left',or 'right'")

        r, c = self.player_pos
        dr, dc = dirs[direction]
        nr, nc = r + dr, c + dc

        if not self.can_move_to(nr, nc):
            return False

        # update player position (terrain remains unchanged)
        self.player_pos = (nr, nc)
        return True

    def display_map(self, bounds=None):
        """
        Return a list of strings representing the map with the player placed as '9'.
        Does NOT modify the underlying terrain.
        """
        if not self.terrain:
            return []

        if bounds is None and getattr(self.terrain,'is_chunked',False):
            from map_viewport import MapViewport
            view = MapViewport(self.terrain.width,self.terrain.height)
            view.center(self.player_pos)
            bounds = view.bounds
        top,left,bottom,right = bounds or (0,0,len(self.terrain),len(self.terrain[0]))

        out = []
        for r in range(top,bottom):
            chars = self.terrain[r][left:right]
            if self.player_pos and self.player_pos[0] == r and left <= self.player_pos[1] < right:
                # insert '*' at player column
                pc = self.player_pos[1]-left
                chars[pc] = '*'
            out.append(''.join(chars))
        return out

    def save_map(self, filename="Main_Map_out.txt"):
        """Write the displayed map (with '*') to a file."""
        with open(filename, "w", encoding="utf-8") as f:
            for line in self.display_map():
                f.write(line + "\n")
