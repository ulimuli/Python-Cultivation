"""One source of species traits for the academy, wild packs and hunting."""
from dataclasses import dataclass
import json
from pathlib import Path
import re
from types import MappingProxyType

from gu_catalogue import catalogue


@dataclass(frozen=True)
class Animal:
    id: str
    name: str
    habitat: str
    path: str
    gu: str
    prey: tuple
    hp: int
    power: int
    food: int
    birth_pct: int
    aggression: int
    mobility: int
    trait: str
    meat: int
    materials: int

    def drops(self, count):
        return (('Food path', self.meat*count), (self.path, self.materials*count))


def register(rows):
    species = {}
    worms = catalogue()['worms']
    for row in rows:
        animal = Animal(**dict(row, prey=tuple(row['prey'])))
        if not re.fullmatch('A[0-9]{3}', animal.id) or animal.id in species:
            raise ValueError(f'Invalid or duplicate species ID {animal.id}')
        if animal.gu not in worms or worms[animal.gu]['path'] != animal.path:
            raise ValueError(f'Invalid symbiotic Gu for {animal.id}')
        if animal.trait not in ('charge','pack','venom','swift','armored','ambush'):
            raise ValueError(animal.trait)
        if animal.habitat not in ('Forest','Grassland','River','Ridge'):
            raise ValueError(animal.habitat)
        for value in (animal.hp,animal.power,animal.food,animal.meat,animal.materials):
            if type(value) is not int or value < 1:
                raise ValueError(animal.id)
        for value in (animal.aggression,animal.birth_pct,animal.mobility):
            if type(value) is not int or not 0 <= value <= 100:
                raise ValueError(animal.id)
        species[animal.id] = animal
    for animal in species.values():
        if animal.id in animal.prey or set(animal.prey)-species.keys():
            raise ValueError(f'Invalid prey for {animal.id}')
    return MappingProxyType(species)


ANIMALS = register(json.loads(Path(__file__).with_name('animals.json').read_text(encoding='utf-8-sig')))
WOLF = ANIMALS['A001']

