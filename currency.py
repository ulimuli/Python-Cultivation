"""The game's sole currency: primeval stones. Old API names remain aliases."""
NAME = 'primeval stones'


def money(amount):
    """Six decimal places allow individual goods to cost fractions of a stone."""
    result = round(amount, 6)
    whole = int(result)
    return whole if result == whole else result


def balance(amount):
    return 'Primeval stones: '+(f'{amount:,.2f}'.rstrip('0').rstrip('.') if abs(amount)>=.01 else f'{amount:,}')


class PrimevalWallet:
    @property
    def primeval_stones(self):
        return getattr(self, '_primeval_stones', 0)

    @primeval_stones.setter
    def primeval_stones(self, amount):
        self._primeval_stones = money(amount)

    @property
    def coins(self):
        return self.primeval_stones

    @coins.setter
    def coins(self, amount):
        self.primeval_stones = amount

    @property
    def user_coins(self):
        return self.primeval_stones

    @user_coins.setter
    def user_coins(self, amount):
        self.primeval_stones = amount
