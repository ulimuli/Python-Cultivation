"""Chinese-inspired romanized names; procedural people, not canon characters."""
import hashlib
import random
from clan_offices import OFFICES

SURNAMES=tuple(dict.fromkeys('''Zhao Qian Sun Li Zhou Wu Zheng Wang Feng Chen Chu Wei Jiang Shen Han Yang Zhu Qin You Xu He Lu Shi Zhang Kong Cao Yan Hua Jin Tao Qi Xie Zou Yu Bai Shui Dou Yun Su Pan Ge Xi Fan Peng Lang Lu Ren Yuan Liu Tang Luo Bi Hao An Chang Fu Bu Gu Meng Ping Huang Mu Xiao Yao Shao Zhan Mao Di Mi Bei Ming Zang Ji Cheng Dai Song Yin Xiong Shu Qu Xiang Dong Liang Du Ruan Lan Min Xi Gong Wen Zhuang Chai Lian Zong Ding Xuan Deng Hong Zuo Cui Niu Gong Sun Liu Shen Nie Chao Gou Leng Xin Guan Kuang Fang Qiu Ning Shang Tie Hei Ye Long Mo Lin Lei Feng Jiang Guo Tian Wan Shen Yue Xue Tong Bao Liao Zeng Duan Hou Qiao Lai Zhai Hu Xia Zhong Sha Pei Xun Rong Luan Wei Shen'''.split())) + ('Gu Yue','Tai Bai','Ou Yang','Si Ma','Shang Guan','Zhu Ge','Xia Hou','Huang Fu','Dong Fang','Nan Gong','Xi Men','Gong Sun','Ling Hu','Mu Rong','Chang Sun','Yu Wen','Si Tu','Si Kong')
GIVEN=tuple(dict.fromkeys('''An Bai Bao Bei Bing Bo Cai Can Chang Chao Chen Cheng Chi Chong Chun Cong Da Dan De Dian Ding Dong Duan Fan Fang Fei Feng Fu Gang Gao Guang Gui Hai Han Hao He Heng Hong Hou Hua Huan Huang Hui Jian Jiang Jie Jin Jing Jun Kai Kang Ke Kun Lan Lei Li Lian Liang Lin Ling Liu Long Lu Luo Man Mei Meng Ming Mo Nan Ning Pei Ping Qian Qiang Qiao Qing Qiu Quan Ran Ren Rong Ru Rui Shan Shao Shen Sheng Shi Shou Shu Shuang Song Su Tai Tao Tian Ting Tong Wan Wei Wen Wu Xi Xia Xian Xiang Xiao Xin Xing Xiu Xuan Xue Yan Yang Yao Ye Yi Yin Ying Yong You Yu Yuan Yue Yun Zhan Zhang Zhao Zhen Zheng Zhi Zhong Zhou Zhu Zi'''.split()))
MODIFIERS=tuple('''Green White Black Red Golden Silver Jade Azure Blue Yellow Pale Crimson Scarlet Amber Verdant Snowy Misty Clouded Clear Silent Hidden Ancient Twin Three Five Seven Nine Hundred Thousand Upper Lower Eastern Western Northern Southern Spring Summer Autumn Winter Bright Dark Moonlit Sunlit Starry Windy Rainy Frosty Shaded Hollow Deep High Low Distant Lonely Quiet Broken Split Fallen Rising Floating Coiled Sleeping Roaring Singing Flowing Still Drifting'''.split())
FEATURES=tuple('''Willow Pine Bamboo Cedar Cypress Peach Plum Apricot Lotus Reed Maple Elm Oak Birch Mulberry Orchid Moss Fern Grass Thorn Vine Flower Leaf Root Stone Rock Jade Copper Iron Bronze Quartz Pearl Sand Clay Salt Snow Frost Ice Rain Cloud Mist Moon Sun Star Wind Thunder Crane Heron Hawk Eagle Swallow Sparrow Deer Wolf Tiger Bear Fox Carp Dragon Serpent Tortoise Spring Brook River Waterfall Lake Pool Marsh Cliff Ridge Summit Peak Ravine Cave Grove Field Terrace'''.split())
LANDFORMS=('Mountain','Valley','Ridge','Hill','River','Lake','Grove','Pass','Basin','Plain','Plateau','Gorge')
ROLES=tuple(office.role for office in OFFICES)
GIVEN_COUNT=len(GIVEN)*(len(GIVEN)-1)
PERSON_NAME_COUNT=len(SURNAMES)*GIVEN_COUNT
PLACE_COUNT=len(MODIFIERS)*len(FEATURES)*len(LANDFORMS)
CLAN_NAME_COUNT=len(SURNAMES)*PLACE_COUNT


def stable_number(value):
    return int.from_bytes(hashlib.blake2b(str(value).encode('utf-8'),digest_size=8).digest(),'big')


def given_name(index):
    a,b=divmod(index % GIVEN_COUNT,len(GIVEN)-1)
    if b>=a: b+=1
    return GIVEN[a]+' '+GIVEN[b]


def personal_name(index):
    family, given=divmod(index % PERSON_NAME_COUNT,GIVEN_COUNT)
    return SURNAMES[family]+' '+given_name(given)


def full_name(surname,given):
    given=given.strip()
    return given if given==surname or given.startswith(surname+' ') else surname+' '+given


def place_name(index):
    pair,form=divmod(index % PLACE_COUNT,len(LANDFORMS))
    modifier,feature=divmod(pair,len(FEATURES))
    return f'{MODIFIERS[modifier]} {FEATURES[feature]} {LANDFORMS[form]}'


def clan_identity(index,seed=0):
    family,place=divmod(index % CLAN_NAME_COUNT,PLACE_COUNT)
    surname=SURNAMES[family]; region=place_name(place)
    rng=random.Random(f'{seed}:{index}:household')
    members=[{'role':role,'name':full_name(surname,given_name(given))}
             for role,given in zip(ROLES,rng.sample(range(GIVEN_COUNT),len(ROLES)))]
    return {'surname':surname,'region':region,'village':f'{surname} Village at {region}',
            'name':f'{surname} Clan of {region}','members':members}


def local_identities(seed,coord,count):
    # Different families and place names per tile; independent of generation order.
    rng=random.Random(f'{seed}:{coord}:names')
    return [clan_identity(family*PLACE_COUNT+place,seed)
            for family,place in zip(rng.sample(range(len(SURNAMES)),count),rng.sample(range(PLACE_COUNT),count))]


