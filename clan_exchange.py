"""Clan contribution rewards backed by the actual treasury and material stores."""
from clans import clan_key, ensure_clans, sync_legacy
from cultivation import rank_of
from economy import resource
import math

STONES = 'primeval_stones'


def access(game):
    local = game.loc_sys
    if local.cur_plc != 'Clan Treasury' or local.ttt or local.place_coord != game.cur_loc:
        return None, 'Visit the Clan Treasury to redeem contribution.'
    tribe = local.active_tribe()
    if tribe is None:
        return None, 'Travel to a clan first.'
    key = clan_key(local.place_coord, tribe['name'])
    state = ensure_clans(game)
    if state['member'] != key:
        return None, 'Contribution rewards are reserved for members of this clan.'
    entry, market = state['records'][key], tribe['market']
    host = market.population.officeholder('Treasury steward')
    if host is None:
        return None, 'The Treasury steward office is vacant.'
    if entry['relation'] <= -25 or entry['people'].get(host['id'], 0) <= -25:
        return None, 'The treasury refuses exchanges while relations are hostile.'
    return (entry, market), ''


def available(market, item):
    if item['item'] == resource('Food path')['item'] and market.population.food < market.population.total*14:
        return 0  # Emergency food stays with the clan until its granary recovers.
    return max(0, item['amount']-market.reserve(item['item']))


def offers(game):
    context, message = access(game)
    if context is None:
        return [], message
    entry, market = context
    rows = [dict(id=STONES, label='Primeval stones', rank=0, stock=int(market.coins),
                 points=2, owned=game.loc_sys.primeval_stones)]
    held = {i['item']: i['amount'] for i in game.user_items}
    for name, item in market.goods.items():
        if item['rank'] > min(market.rank, rank_of(game.rea)) or item['amount'] <= 0:
            continue
        rows.append(dict(id=name, label=name, rank=item['rank'], stock=available(market, item),
                         points=max(1,math.ceil(market.price(name,True)*2)), owned=held.get(name, 0)))
    return rows, f"Spendable contribution: {entry['contribution']} | Lifetime merit: {entry['merit']}"


def redeem(game, name, quantity=1):
    context, message = access(game)
    if context is None:
        return message
    if quantity is not None and (type(quantity) is not int or quantity <= 0):
        return 'Choose a positive reward quantity.'
    entry, market = context
    if name == STONES:
        count = min(entry['contribution']//2, int(market.coins))
        if quantity is not None:
            count = min(count, quantity)
        if not count:
            return 'No redemption: check contribution and the clan treasury.'
        points = count*2
        market.coins -= count
        game.loc_sys.primeval_stones += count
        label = 'primeval stones'
    else:
        item = market.goods.get(name)
        if item is None or item['rank'] > min(market.rank, rank_of(game.rea)):
            return 'This material is beyond your supported cultivation rank.'
        maximum = available(market, item)
        if quantity is not None:
            maximum = min(maximum, quantity)
        count = points = 0
        for offset in range(min(100000,maximum)):
            price = max(1,math.ceil(market.price(name,True,item['amount']-offset)*2))
            if points+price > entry['contribution']:
                break
            count += 1; points += price
        if not count:
            return 'No redemption: check contribution, clan stores and emergency reserves.'
        owned = next((i for i in game.user_items if i['item'] == name), None)
        if owned is None:
            owned = dict(item, amount=0); game.user_items.append(owned)
        owned['amount'] += count
        item['amount'] -= count
        label = name
    entry['contribution'] -= points
    sync_legacy(game)
    game.refresh_stats()
    return f'Redeemed {count} {label} for {points} contribution. Lifetime merit is retained.'
