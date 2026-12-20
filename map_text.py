"""Write a colored letter grid or update only its changed characters."""


_OVERLAY_TAGS = frozenset(('selected', 'trade_route', 'sel'))


def patch_cells(text, changes):
    """Replace changed cells using zero-based row and column coordinates.

    Each change is ``(row, column, (glyph, color, world_coordinate))``. The
    world coordinate belongs to the caller's cell grid; only glyph/color are
    written to Tk. Background and selection overlays retain their ranges,
    while obsolete foreground tags are removed from the replaced character.
    Text dimensions, scroll position and its normal/disabled state are kept.
    Return the number of characters actually changed.
    """
    if hasattr(text,'render_cells'):
        return text.patch_cells(changes)
    requested = {}
    for row, column, cell in changes:
        glyph, color = cell[:2]
        if (type(row) is not int or type(column) is not int or row < 0 or column < 0
                or not isinstance(glyph, str) or len(glyph) != 1 or glyph in '\r\n'):
            raise ValueError('Map patches need an existing cell and one non-newline letter.')
        requested[row, column] = glyph, color
    if not requested:
        return 0

    foreground_tags, replacements, colors = {}, [], {}
    for (row, column), (glyph, color) in requested.items():
        index = f'{row+1}.{column}'
        end = index+'+1c'
        current = text.get(index, end)
        if not current or current == '\n' or str(text.index(index)) != index:
            raise ValueError('Map patches cannot extend rows or replace newlines.')
        tags = tuple(map(str, text.tag_names(index)))
        kept, old_colors = [], []
        for tag in tags:
            if tag not in foreground_tags:
                foreground_tags[tag] = bool(text.tag_cget(tag, 'foreground'))
            if tag in _OVERLAY_TAGS or not foreground_tags[tag]:
                kept.append(tag)
            else:
                old_colors.append(tag)
        color_tag = 'map_color_'+color
        if current == glyph and old_colors == [color_tag]:
            continue
        replacements.append((index, end, glyph, (*kept, color_tag)))
        colors[color_tag] = color
    if not replacements:
        return 0

    state = str(text.cget('state'))
    if state != 'normal':
        text.config(state='normal')
    try:
        for tag, color in colors.items():
            text.tag_configure(tag, foreground=color)
            text.tag_raise(tag)
        for index, end, glyph, tags in replacements:
            text.delete(index, end)
            text.insert(index, glyph, tags)
    finally:
        if state != 'normal':
            text.config(state=state)
    return len(replacements)


def draw_cells(text, cells):
    if hasattr(text,'render_cells'):
        text.render_cells(cells)
        return
    lines = [''.join(cell[0] for cell in row) for row in cells]
    text.config(state='normal')
    text.delete('1.0','end')
    text.insert('1.0','\n'.join(lines))
    colors = {}
    for row,line in enumerate(cells,1):
        col = 0
        while col < len(line):
            end,color = col+1,line[col][1]
            while end < len(line) and line[end][1] == color:
                end += 1
            colors.setdefault(color,[]).extend((f'{row}.{col}',f'{row}.{end}'))
            col = end
    for color,ranges in colors.items():
        tag = 'map_color_'+color
        text.tag_configure(tag,foreground=color)
        text.tag_add(tag,*ranges)
        text.tag_raise(tag)
    text.config(state='disabled')
