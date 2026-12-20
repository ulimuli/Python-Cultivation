"""Explicit world scale; population stays compressed regardless of density."""
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class WorldOptions:
    settlements: int = 3000
    population_multiplier: int = 1
    width: int = 16000
    height: int = 16000

    def __post_init__(self):
        for field, minimum, maximum in (('settlements',5,10000),
                ('population_multiplier',1,1000),('width',24,100000),('height',24,100000)):
            value = getattr(self,field)
            if type(value) is not int or not minimum <= value <= maximum:
                raise ValueError(f'{field.replace("_"," ")} must be an integer from {minimum:,} to {maximum:,}.')
        if self.settlements > (self.width-2)*(self.height-2):
            raise ValueError('The requested settlements do not fit in the world.')

    def to_state(self): return asdict(self)

    @classmethod
    def from_state(cls, state):
        if not isinstance(state,dict) or set(state) != {'settlements','population_multiplier','width','height'}:
            raise ValueError('Invalid world settings.')
        return cls(**state)


POPULATION_DENSITIES = {'Ordinary':1,'Crowded (10×)':10,'Vast (100×)':100}
