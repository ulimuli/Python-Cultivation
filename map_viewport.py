"""A bounded camera for a letter map, independent of Tk and world storage."""


class MapViewport:
    """Translate a small Text grid to absolute coordinates in a large world."""

    def __init__(self, world_width, world_height, width=160, height=100,
                 origin=(0, 0), scale=1):
        self.world_width = max(1, int(world_width))
        self.world_height = max(1, int(world_height))
        self.width = max(1, min(int(width), self.world_width))
        self.height = max(1, min(int(height), self.world_height))
        self.scale = max(1, int(scale))
        self.origin = (0, 0)
        self.move_to(*origin)

    @property
    def bounds(self):
        """Return top, left, bottom, right, with exclusive bottom/right edges."""
        row, col = self.origin
        return (row, col, min(self.world_height,row+self.height*self.scale),
                min(self.world_width,col+self.width*self.scale))

    @property
    def span(self):
        return (min(self.world_height,self.height*self.scale),
                min(self.world_width,self.width*self.scale))

    def move_to(self, row, col):
        rows,columns = self.span
        self.origin = (max(0, min(int(row), self.world_height-rows)),
                       max(0, min(int(col), self.world_width-columns)))
        return self.origin

    def center(self, coord):
        rows,columns = self.span
        return self.move_to(coord[0]-rows//2, coord[1]-columns//2)

    def pan(self, rows=0, columns=0):
        row, col = self.origin
        return self.move_to(row+rows, col+columns)

    def contains(self, coord):
        top, left, bottom, right = self.bounds
        return top <= coord[0] < bottom and left <= coord[1] < right

    def ensure_visible(self, coord, margin=8):
        """Pan only when a moving character reaches an edge of the camera."""
        row, col = self.origin
        rows,columns = self.span
        row_margin = min(max(0, margin)*self.scale, (rows-1)//2)
        col_margin = min(max(0, margin)*self.scale, (columns-1)//2)
        if coord[0] < row+row_margin:
            row = coord[0]-row_margin
        elif coord[0] >= row+rows-row_margin:
            row = coord[0]-rows+row_margin+1
        if coord[1] < col+col_margin:
            col = coord[1]-col_margin
        elif coord[1] >= col+columns-col_margin:
            col = coord[1]-columns+col_margin+1
        return self.move_to(row, col)

    def world_coord(self, local_row, local_col):
        if not (0 <= local_row < self.height and 0 <= local_col < self.width):
            return None
        rows,columns = self.span
        return (self.origin[0]+(local_row*rows//self.height+(local_row+1)*rows//self.height-1)//2,
                self.origin[1]+(local_col*columns//self.width+(local_col+1)*columns//self.width-1)//2)

    def text_index(self, coord):
        """Return the Tk Text index for a visible world coordinate, or None."""
        if not self.contains(coord):
            return None
        rows,columns = self.span
        row = ((coord[0]-self.origin[0]+1)*self.height-1)//rows
        col = ((coord[1]-self.origin[1]+1)*self.width-1)//columns
        return f'{row+1}.{col}'

    def coord_from_index(self, index):
        """Translate a numeric Tk Text index, rejecting its newline/end cell."""
        try:
            row, col = (int(part) for part in index.split('.'))
        except (TypeError, ValueError, AttributeError):
            return None
        return self.world_coord(row-1, col)

    def resize(self, width, height, anchor=None, scale=None):
        """Resize without changing the world tile at the center by default."""
        if anchor is None:
            rows,columns = self.span
            anchor = (self.origin[0]+rows//2, self.origin[1]+columns//2)
        self.width = max(1, min(int(width), self.world_width))
        self.height = max(1, min(int(height), self.world_height))
        if scale is not None:
            self.scale = max(1,int(scale))
        return self.center(anchor)

    def rows(self, terrain):
        """Read at most width × height tiles, from dense or chunked terrain."""
        top, left, bottom, right = self.bounds
        if self.scale != 1:
            raise ValueError('Coarse camera terrain must use bounded overview sampling.')
        return tuple(''.join(terrain[row][left:right]) for row in range(top, bottom))

