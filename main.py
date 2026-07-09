import random
import sys
import time
import tkinter as tk
from tkinter import ttk
from Map import Map
from Inventory_System import Inv_system
from location import Loc_sys
from Time import Timming
from start import Starting
from mao_generator import Map_generator

#Inv_system.count_item(Inv_system(self.root,self.Items,self.coins), name="Bread", amount=-10)
class Game():
    def __init__(self):
        self.location = None
        self.bls = int(100)  #speed of cultivation percent
        self.cue = int(0)  # cultivation *points*
        self.ct = int(0)  #time picked to train
        self.rea = int(1)  #cultivation realm in number
        self.rsn = int(1)  #cultivation lvl in a realm
        self.step = "Qi Gathering"  # realm name
        self.cr = 100
        self.acr = int(100)
        self.psc = None  #part of a sect
        self.sfr_HSS = int(0)  #relation to Heavenly Sword Sect
        self.sfr_DBS = int(0)  #same Demonic
        self.sfr_MLS = int(0)  # Lotus
        self.sfr_ALS = int(0)  # Azure Cloud Sect
        self.rwsi = int(0)  #the relation with the sect you are currently in
        self.otu = int(0)  #if you reach 100 relations goes to 1 to stop infinite gain
        self.rw25 = int(0)
        self.rw50 = int(0)
        self.rw100 = int(0)
        self.gs = None  #gender
        self.nm = None  #name
        self.cp = int(0)  #combat power
        self.sps = int(10)  #size of the spirit sea
        self.qq = int(1)  #quality of Qi
        self.pc = int(0)  # percent of finishing the Core
        self.ins = int(0)  # size of the nascent soul
        self.exd = int(0)  #domain size
        self.dac = int(0)  #percent of connection with dao
        self.uip = None
        self.pr = 0
        self.bt1 = 0
        self.bt2 = 0
        self.bt3 = 0
        self.bt4 = 0
        self.sr = 0  #sect rank
        self.rp = int(0)  #reputation in sects
        self.starting_map_token = 1
        self.second = int(1)
        self.minute = int(1)
        self.hour = int(0)
        self.day = int(1)
        self.month = int(1)
        self.year = int(103)
        self.btc = int(0)  #base travel cost time
        self.dct = int(0)  #daily cultivation time
        self.place = None  #player location
        self.dft = int(2)  # daily free time need
        self.dsn = int(6)   # daily sleep need
        self.dwt = int(0)   # daily work time
        self.dea = int(0)   # daily eat amount
        self.selected_group = 1 # standard activity (time manager)
        self.Activities = [
            {"name": "Cultivation", "color": "#bfbfbf"},
            {"name": "Work", "color": "#6b8e23"},
            {"name": "Free Time", "color": "#9370db"},
            {"name": "Sleep", "color": "#5b7bd5"},
            {"name": "Eat","color": "#FFD700"}
        ]
        self.hours = [-1] * 24  #used for the Time Manager hopefully :(
        self.rect_ids = [None] * 24
        self._dragging = False
        self._last_painted = None #please work (up until now Time Stuff)
        self.Items = [
            {"item": "simple Garment", "amount": 0, "category": "Equipment", "value": 10, "weight": 1},
            {"item": "leather Boots", "amount": 0, "category": "Equipment", "value": 25, "weight": 2},

            {"item": "Bread", "amount": 0, "category": "Food", "value": 1, "weight": 1},
            {"item": "cooked meat", "amount": 0, "category": "Food", "value": 4, "weight": 1},
            {"item": "ration pack", "amount": 0, "category": "Food", "value": 5, "weight": 1.5},

            {"item": "health potion", "amount": 0, "category": "Consumables", "value": 20, "weight": 0.5},
            {"item": "stamina potion", "amount": 0, "category": "Consumables", "value": 15, "weight": 0.4},
            {"item": "bandage", "amount": 0, "category": "Consumables", "value": 2, "weight": 0.2},
            {"item": "torch", "amount": 0, "category": "Consumables", "value": 2, "weight": 1},

            {"item": "luck charm", "amount": 0, "category": "Talisman", "value": 45, "weight": 0.1},

            {"item": "iron ore", "amount": 0, "category": "Refinement Resources", "value": 2, "weight": 3},
            {"item": "copper ore", "amount": 0, "category": "Refinement Resources", "value": 1, "weight": 2.5},
            {"item": "steel ingot", "amount": 0, "category": "Refinement Resources", "value": 40, "weight": 5},

        ]

        self.user_items = [
            {"item": "simple Garment", "amount": 1, "category": "Equipment", "value": 10, "weight": 1},
            {"item": "leather Boots", "amount": 1, "category": "Equipment", "value": 25, "weight": 2},
            {"item": "Bread", "amount": 5, "category": "Food", "value": 1, "weight": 1},
            {"item": "bandage", "amount": 2, "category": "Consumables", "value": 2, "weight": 0.2}

        ]

        self.coins = int(10)
        self.loc_nr = 0

        self.start_up = 1

        self.completed_activity = []


    def del_butn(self):
        try:
            self.butt1.destroy()
            self.butt2.destroy()
            self.butt3.destroy()
            self.butt4.destroy()
            print("Del_Button just works")
        except:
            print("OK del-button seems to do nothing")

    def create_butn(self):
        pass

    def uin(self):
        self.uip = self.inp.get()
        self.inp.delete(0, tk.END)
        if self.pr == 0:
            self.pr += 1
            game.gmae_start()

    def combat(self):
        lwp = self.cp - 50
        hwp = self.cp + 50
        self.output.insert(tk.END, "Who do you want to fight with?\n")
        self.output.insert(tk.END, "\n")
        nl = ["Mo Tianxie", "Xie Wuhen", "Bai Mingsheng", "Guo Zhenhai",
              "Hei Wulian", "Zhao Tiansha", "Feng Luoxian", "Yan Wujian", "Du Chengkong", "Luo Hengzhi"]  #list bad guys
        e1 = random.randrange(lwp, hwp)
        e2 = random.randrange(lwp, hwp)
        e3 = random.randrange(lwp, hwp)
        e4 = random.randrange(lwp, hwp)

        self.output.insert(tk.END, f"1 {random.choice(nl)} Combat Power: {e1}\n")
        self.output.insert(tk.END, f"2 {random.choice(nl)} Combat Power: {e2}\n")
        self.output.insert(tk.END, f"3 {random.choice(nl)} Combat Power: {e3}\n")
        self.output.insert(tk.END, f"4 {random.choice(nl)} Combat Power: {e4}\n")

        self.butt1 = tk.Button(self.root, height=2, width=4, text="1", command=lambda: game.fdt1(e1))
        self.butt1.place(x=559, y=340)

        self.butt2 = tk.Button(self.root, height=2, width=4, text="2", command=lambda: game.fdt2(e2))
        self.butt2.place(x=629, y=340)

        self.butt3 = tk.Button(self.root, height=2, width=4, text="3", command=lambda: game.fdt3(e3))
        self.butt3.place(x=559, y=380)

        self.butt4 = tk.Button(self.root, height=2, width=4, text="4", command=lambda: game.fdt4(e4))
        self.butt4.place(x=629, y=380)

        self.output.insert(tk.END, "\n")
        self.output.yview(tk.END)

    def fdt1(self, e1):
        if e1 < self.cp:
            self.output.insert(tk.END, "You won against your enemy\n")
        else:
            self.output.insert(tk.END, "You lost but you were able to survive\n")
        self.bt1 += 1

        for bt in [self.butt1, self.butt2, self.butt3, self.butt4]:
            try:
                bt.destroy()
            except:
                pass

        self.output.yview(tk.END)

    def fdt2(self, e2):
        if e2 < self.cp:
            self.output.insert(tk.END, "You won against your enemy\n")
        else:
            self.output.insert(tk.END, "You lost but you were able to survive\n")
        self.bt2 += 1
        for bt in [self.butt1, self.butt2, self.butt3, self.butt4]:
            try:
                bt.destroy()
            except:
                pass
        self.output.yview(tk.END)

    def fdt3(self, e3):
        if e3 < self.cp:
            self.output.insert(tk.END, "You won against your enemy\n")
        else:
            self.output.insert(tk.END, "You lost but you were able to survive\n")
        self.bt3 += 1

        for bt in [self.butt1, self.butt2, self.butt3, self.butt4]:
            try:
                bt.destroy()
            except:
                pass
        self.output.yview(tk.END)

    def fdt4(self, e4):
        if e4 < self.cp:
            self.output.insert(tk.END, "You won against your enemy\n")
        else:
            self.output.insert(tk.END, "You lost but you were able to survive\n")
        self.bt4 += 1
        for bt in [self.butt1, self.butt2, self.butt3, self.butt4]:
            try:
                bt.destroy()
            except:
                pass
        self.output.yview(tk.END)

    def start(self):
        if self.start_up == 1:

            self.start_up = 0
            self.starting = Starting(self.root)
            self.starting.starting_screen()




    def window(self,):
        game.del_butn()
        self.root = tk.Tk()
        self.root.geometry("700x600")
        self.root.title("Python-Cultivation")
        self.root.resizable(False, False)
        self.root.attributes("-fullscreen", True)

        #self.start()

        x = 900
        y = 500

        self.cp = self.rea * 100

        self.output = tk.Text(self.root, height=14, width=79, highlightthickness=0)
        self.output.place(x=0, y=0)

        self.map = tk.Text(self.root, height=55, width=200, highlightthickness=0)
        self.map.place(x=0, y=200)

        #self.inp = tk.Entry(self.root, width=61)
        #self.inp.place(x=0, y=460)

        self.but1 = tk.Button(self.root, height=2, width=4, text="Location", command=lambda: game.loc())
        self.but1.place(x=x + 559, y=0)

        self.but2 = tk.Button(self.root, height=2, width=4, text="Sect", command=lambda: game.sects(0))
        self.but2.place(x=x + 629, y=0)

        self.but3 = tk.Button(self.root, height=2, width=4, text="Fight", command=game.combat)
        self.but3.place(x=x + 559, y=40)

        self.but4 = tk.Button(self.root, height=2, width=4, text="Time", command=lambda: game.time_manager())
        self.but4.place(x=x + 629, y=40)

        self.but5 = tk.Button(self.root, height=2, width=4, text="Inventory", command=lambda: game.inventory())
        self.but5.place(x=x + 559, y=80)

        self.but6 = tk.Button(self.root, height=2, width=4, text="Ascension", command=game.realms)
        self.but6.place(x=x + 629, y=80)

        # self.but7 = tk.Button(self.root, height=2, width=4, text="Yes", command=game.yes)
        # self.but7.place(x=x+559, y=340)

        # self.but8 = tk.Button(self.root, height=2, width=4, text="No", command=game.no)
        # self.but8.place(x=x+629, y=340)

        #self.but9 = tk.Button(self.root, height=2, width=8, text="Enter", command=game.uin)
        #self.but9.place(x=x + 559, y=450)

        self.buttime1 = tk.Button(self.root, height=2, width=5, text="1 Second", command=lambda: game.dtime(1))
        self.buttime1.place(x=30, y=y + 490)

        self.buttime2 = tk.Button(self.root, height=2, width=5, text="5 Seconds", command=lambda: game.dtime(5))
        self.buttime2.place(x=110, y=y + 490)

        self.buttime3 = tk.Button(self.root, height=2, width=5, text="30 Seconds", command=lambda: game.dtime(30))
        self.buttime3.place(x=190, y=y + 490)

        self.buttime4 = tk.Button(self.root, height=2, width=5, text="1 Minute", command=lambda: game.dtime(60))
        self.buttime4.place(x=270, y=y + 490)

        self.buttime5 = tk.Button(self.root, height=2, width=5, text="5 Minutes", command=lambda: game.dtime(60 * 5))
        self.buttime5.place(x=350, y=y + 490)

        self.buttime6 = tk.Button(self.root, height=2, width=5, text="30 Minutes", command=lambda: game.dtime(60 * 30))
        self.buttime6.place(x=430, y=y + 490)

        self.buttime7 = tk.Button(self.root, height=2, width=5, text="1 Hour", command=lambda: game.dtime(60 * 60))
        self.buttime7.place(x=510, y=y + 490)

        self.buttime8 = tk.Button(self.root, height=2, width=5, text="5 Hours", command=lambda: game.dtime(60 * 60 * 5))
        self.buttime8.place(x=590, y=y + 490)

        self.buttime9 = tk.Button(self.root, height=2, width=5, text="1 day", command=lambda: game.time(1))
        self.buttime9.place(x=670, y=y + 490)

        self.buttime10 = tk.Button(self.root, height=2, width=5, text="5 days", command=lambda: game.time(5))
        self.buttime10.place(x=750, y=y + 490)

        self.buttime11 = tk.Button(self.root, height=2, width=5, text="1 Month", command=lambda: game.time(30))
        self.buttime11.place(x=830, y=y + 490)

        self.buttime12 = tk.Button(self.root, height=2, width=5, text="6 Months", command=lambda: game.time(30 * 6))
        self.buttime12.place(x=910, y=y + 490)

        self.buttime13 = tk.Button(self.root, height=2, width=5, text="1 Year", command=lambda: game.time(30 * 12))
        self.buttime13.place(x=990, y=y + 490)

        self.buttime14 = tk.Button(self.root, height=2, width=5, text="10 Years",
                                   command=lambda: game.time(30 * 12 * 10))
        self.buttime14.place(x=1070, y=y + 490)

        self.buttime15 = tk.Button(self.root, height=2, width=5, text="50 Years",
                                   command=lambda: game.time(30 * 12 * 5000))
        self.buttime15.place(x=1150, y=y + 490)

        self.cpl = tk.Label(self.root, height=2, width=15, text=f"Combat Power:\n {self.cp}")
        self.cpl.place(x=x + 559, y=120)

        self.drc = tk.Label(self.root, height=2, width=15, text=f"{self.rsn} level of \n{self.step} realm")
        self.drc.place(x=x + 559, y=160)

        self.kph = tk.Label(self.root, height=2, width=15, text=f"Cultivation Xp: \n{self.cue:.0f}")
        self.kph.place(x=x + 559, y=205)

        self.xpn = tk.Label(self.root, height=2, width=15, text=f"XP for next level:\n {self.acr}")
        self.xpn.place(x=x + 559, y=250)

        self.date = tk.Label(self.root, height=2, width=15, text=f"{self.day}.{self.month}.{self.year} ")
        self.date.place(x=x + 559, y=290)

        #location code


        #travel code
        self.root.bind_all("<w>", lambda e: self.travel(1, "up"))
        self.root.bind_all("<a>", lambda e: self.travel(1, "left"))
        self.root.bind_all("<s>", lambda e: self.travel(1, "down"))
        self.root.bind_all("<d>", lambda e: self.travel(1, "right"))

        self.loc_sys = Loc_sys(self.root, self.place, self.loc_nr, self.dct, self.bls, self.cue,
                               self.second,
                               self.minute, self.hour, self.day, self.month, self.year, self.Items, self.user_items,
                               self.coins, self.dwt)

        if self.starting_map_token == 1:
            game.travel(start_call=self.starting_map_token)

        self.output.delete("1.0", "end")

        self.output.insert(tk.END, "Welcome to Python-Cultivation!\n")
        self.output.insert(tk.END, "\n")
        self.output.insert(tk.END, f"You are currently in {self.place} you can visit the local Collection\n")
        #self.output.insert(tk.END, "You open your eyes to a world with vast towering mountains,"
                                   #" their peaks covered in mist, stretch endlessly into the heavens."
                                   #" The air is filled with Qi, an unseen force that allows you to cultivate.\n")
        self.output.insert(tk.END, "\n")
        #I think the welcome text does not fit anymore as there are currently not really mountains in the game yet
        #self.output.insert(tk.END, "What is your name in this vast world\n")

        self.inv = Inv_system()

        self.root.mainloop()

    def end(self):
        pass

    def yes(self):
        self.output.insert(tk.END, "Yes\n")

    def no(self):
        self.output.insert(tk.END, "No\n")

    def gmae_start(self):

        self.nm = self.uip
        self.uip = None

        self.output.insert(tk.END, "What is your gender?\n")
        self.man = tk.Button(self.root, height=2, width=4, text="Man", command=game.gedm)
        self.man.place(x=559, y=380)

        self.women = tk.Button(self.root, height=2, width=4, text="Women", command=game.gedw)
        self.women.place(x=629, y=380)

    def gedm(self):
        self.gs = "Man"
        self.output.insert(tk.END, f"You are {self.nm} and you are a {self.gs}\n")
        self.man.destroy()
        self.women.destroy()
        self.output.insert(tk.END, "From now on you can do whatever you want\n")

    def gedw(self):
        self.gs = "Women"
        self.output.insert(tk.END, f"You are {self.nm} and you are a {self.gs}\n")
        self.women.destroy()
        self.man.destroy()
        self.output.insert(tk.END, "From now on you can do whatever you want\n")

    def sects(self, c):
        game.del_butn()

        if self.psc == None:

            nsc = ["1 Heavenly Sword Sect\n", "2 Demonic Blood Sect\n", "3 Mystic Lotus Sect\n",
                   "4 Azure Cloud Sect\n"]  #names of the sects
            self.output.insert(tk.END, "")
            for sect in nsc:
                self.output.insert(tk.END, sect)
            self.butt1 = tk.Button(self.root, height=2, width=4, text="1", command=game.sdt1)
            self.butt1.place(x=559, y=340)
            self.bt1 = 1

            self.butt2 = tk.Button(self.root, height=2, width=4, text="2", command=game.sdt2)
            self.butt2.place(x=629, y=340)
            self.bt2 = 1

            self.butt3 = tk.Button(self.root, height=2, width=4, text="3", command=game.sdt3)
            self.butt3.place(x=559, y=380)
            self.bt3 = 1

            self.butt4 = tk.Button(self.root, height=2, width=4, text="4", command=game.sdt4)
            self.butt4.place(x=629, y=380)
            self.bt4 = 1

        else:
            self.output.insert(tk.END, "Do you want to (1) improve relations with your sect or "
                                       "(2) do you want to increase your rank in the sect? \n")
            self.butt1 = tk.Button(self.root, height=2, width=4, text="1", command=lambda: game.sects(1))
            self.butt1.place(x=559, y=340)
            self.bt1 = 1

            self.butt2 = tk.Button(self.root, height=2, width=4, text="2", command=lambda: game.sects(2))
            self.butt2.place(x=629, y=340)
            self.bt2 = 1
            self.output.yview(tk.END)

            if c == 2:
                game.del_butn()
                if self.sr == 0:
                    pass
                elif self.sr == 1:
                    self.output.insert(tk.END, "You are currently a outer disciple"
                                               " but you can improve your rank in the sect, by doing:\n")
                    self.output.insert(tk.END, "\n")
                    self.output.insert(tk.END, "1 Help with some regular tasks\n")
                    self.output.insert(tk.END, "2 do easy sect missions\n")
                    self.output.insert(tk.END, "3 Gather firewood and water for the sect’s communal areas\n")
                    self.output.insert(tk.END, "4 Gather herbs or resources for the sect\n")

                    self.butt1 = tk.Button(self.root, height=2, width=4, text="1", command=lambda: game.sri(1))
                    self.butt1.place(x=559, y=340)
                    self.bt1 = 1

                    self.butt2 = tk.Button(self.root, height=2, width=4, text="2", command=lambda: game.sri(1))
                    self.butt2.place(x=629, y=340)
                    self.bt2 = 1

                    self.butt3 = tk.Button(self.root, height=2, width=4, text="3", command=lambda: game.sri(1))
                    self.butt3.place(x=559, y=380)
                    self.bt3 = 1

                    self.butt4 = tk.Button(self.root, height=2, width=4, text="4", command=lambda: game.sri(1))
                    self.butt4.place(x=629, y=380)
                    self.bt4 = 1

                elif self.sr == 2:
                    self.output.insert(tk.END, "You are currently a inner disciple"
                                               " but you can improve your rank in the sect, by doing:\n")
                    self.output.insert(tk.END, "\n")
                    self.output.insert(tk.END, "1 Scout potential outer disciples for the sect\n")
                    self.output.insert(tk.END, "2 Assist in managing and training outer disciples\n")
                    self.output.insert(tk.END, "3 Guard the sect entrance or patrol the outer grounds\n")
                    self.output.insert(tk.END, "4 Assist in setting up and maintaining training grounds\n")

                    self.butt1 = tk.Button(self.root, height=2, width=4, text="1", command=lambda: game.sri(2))
                    self.butt1.place(x=559, y=340)
                    self.bt1 = 1

                    self.butt2 = tk.Button(self.root, height=2, width=4, text="2", command=lambda: game.sri(2))
                    self.butt2.place(x=629, y=340)
                    self.bt2 = 1

                    self.butt3 = tk.Button(self.root, height=2, width=4, text="3", command=lambda: game.sri(2))
                    self.butt3.place(x=559, y=380)
                    self.bt3 = 1

                    self.butt4 = tk.Button(self.root, height=2, width=4, text="4", command=lambda: game.sri(2))
                    self.butt4.place(x=629, y=380)
                    self.bt4 = 1

                elif self.sr == 3:
                    self.output.insert(tk.END, "You are currently a core disciple"
                                               " but you can improve your rank in the sect, by doing:\n")
                    self.output.insert(tk.END, "\n")
                    self.output.insert(tk.END, "1 Train and mentor inner disciples\n")
                    self.output.insert(tk.END, "2 Guard the sect treasury \n")
                    self.output.insert(tk.END, "3 help the elders\n")
                    self.output.insert(tk.END, "4 help supervising training fights\n")

                    self.butt1 = tk.Button(self.root, height=2, width=4, text="1", command=lambda: game.sri(3))
                    self.butt1.place(x=559, y=340)
                    self.bt1 = 1

                    self.butt2 = tk.Button(self.root, height=2, width=4, text="2", command=lambda: game.sri(3))
                    self.butt2.place(x=629, y=340)
                    self.bt2 = 1

                    self.butt3 = tk.Button(self.root, height=2, width=4, text="3", command=lambda: game.sri(3))
                    self.butt3.place(x=559, y=380)
                    self.bt3 = 1

                    self.butt4 = tk.Button(self.root, height=2, width=4, text="4", command=lambda: game.sri(3))
                    self.butt4.place(x=629, y=380)
                    self.bt4 = 1

                #elif self.sr == 4:
                #   self.output.insert(tk.END,"You are currently a elder"
                #                            " but you can improve your rank in the sect, by doing:\n")
                #elif self.sr == 5:
                #   self.output.insert(tk.END,"You are currently the sect leader\n")
            elif c == 1:
                game.del_butn()
                if self.psc != None:
                    if self.otu == 1:
                        self.output.insert(tk.END, "You already reached max relations with your sect\n")
                    ri = random.randrange(5, 20)
                    self.rwsi += ri
                    self.output.insert(tk.END,
                                       f"You were able to improve your relation with {self.psc} to {self.rwsi}\n")
                    if 1 <= self.rwsi < 25:
                        self.output.insert(tk.END,
                                           f"If you reach 25 relations with {self.psc} you will be able to reach a new cultivation level\n")
                    elif 25 <= self.rwsi < 50:
                        if self.rw25 == 1:
                            self.output.insert(tk.END,
                                               "If you are able to reach 50 relations a wise elder will teach you\n")
                        else:
                            self.output.insert(tk.END, "Congratulation you reached relations up to 25.\n"
                                                       " You are getting toughed by a new elder and you try to reach a new cultivation level\n")
                            self.rw25 = 1

                            if self.rsn == 9:
                                self.output.insert(tk.END, f"As you are currently in the peek of {self.step}\n"
                                                           f" the elder was not able to help you break through but you got 1000 cultivation xp\n")
                                self.cue += 1000
                                self.kph.config(text=f"Cultivation Xp: \n{self.cue}")
                            else:
                                self.rea += 1
                                self.rsn += 1
                                self.output.insert(tk.END, "You were able to reach a new cultivation level\n")
                                self.drc.config(text=f"{self.rsn} level of \n{self.step} realm")
                    elif 50 <= self.rwsi < 100:
                        if self.rw50 == 1:
                            self.output.insert(tk.END,
                                               "If you reach 100 relations the sect master will teach you personally\n")
                        else:
                            self.output.insert(tk.END, "Fabulous you reached 50 relations.\n"
                                                       " A wise elder guided you on your way and you broke through 2 cultivation levels.\n")
                            self.rw50 = 1
                            if self.rsn >= 8:
                                self.output.insert(tk.END, f"As you are currently in the {self.rsn} of {self.step}\n"
                                                           f" the elder was not able to help you break through but you got 2500 cultivation xp")
                                self.cue += 2500
                                self.kph.config(text=f"Cultivation Xp: \n{self.cue}")
                            else:
                                self.rea += 2
                                self.rsn += 2
                                self.drc.config(text=f"{self.rsn} level of \n{self.step} realm")
                    elif self.rwsi >= 100:
                        if self.rw100 == 1:
                            self.output.insert(tk.END, "The sect master already guided you\n")
                        else:
                            self.output.insert(tk.END, f"Magnificent you reached 100 relations with the {self.psc}.\n"
                                                       f"The sect master taught you and you were able to reach the peak in the {self.step} realm.")
                            nfm = 9 - self.rsn
                            self.rsn += nfm
                            self.rea += nfm
                            self.drc.config(text=f"{self.rsn} level of \n{self.step} realm")
                            self.rw100 = 1
                            if nfm == 0:
                                self.output.insert(tk.END, "You are already at the peak "
                                                           "but the sect master was able to teach you so much that now you can break through on your own\n")
                                self.cue += self.acr

                            self.otu = 1

        self.cp = self.rea * 100
        self.cpl.config(text=f"Combat Power:\n {self.cp}")
        self.kph.config(text=f"Cultivation Xp: \n{self.cue:.0f}")
        self.output.yview(tk.END)

    def sri(self, cr):
        game.del_butn()
        self.rp += 10
        if cr == 1:
            nr = "Inner disciple"
        elif cr == 2:
            nr = "Core disciple"
        elif cr == 3:
            nr = "Sect Elder"
        elif cr == 4:
            nr = "Sect Leader"
        if self.rp == 100:
            self.output.insert(tk.END, f"You reached the rank of {nr}\n")
            self.sr = 2
        elif self.rp == 200:
            self.output.insert(tk.END, f"You reached the rank of {nr}\n")
            self.sr = 3
        elif self.rp == 300:
            self.output.insert(tk.END, f"You reached the rank of {nr}\n")
        self.output.insert(tk.END, f"You completed your task and are now closer to reach the rank of {nr}\n")

    def sdt1(self):
        self.psc = "Heavenly Sword Sect"
        rws = self.sfr_HSS
        self.output.insert(tk.END, f"You joined {self.psc} as a outer disciple\n")
        self.sr = 1
        self.bt1 = 1
        game.del_butn()
        self.output.yview(tk.END)

    def sdt2(self):
        self.psc = "Demonic Blood Sect"
        rws = self.sfr_DBS
        self.output.insert(tk.END, f"You joined {self.psc} as a outer disciple\n")
        self.sr = 1
        self.bt2 = 1
        game.del_butn()
        self.output.yview(tk.END)

    def sdt3(self):
        self.psc = "Mystic Lotus Sect"
        rws = self.sfr_MLS

        self.output.insert(tk.END, f"You joined {self.psc} as a outer disciple\n")
        self.sr = 1
        self.bt3 = 1
        game.del_butn()
        self.output.yview(tk.END)

    def sdt4(self):
        self.psc = "Azure Cloud Sect"
        rws = self.sfr_ALS
        self.output.insert(tk.END, f"You joined {self.psc} as a outer disciple\n")
        self.sr = 1
        self.bt4 = 1
        game.del_butn()
        self.output.yview(tk.END)

    def realms(self):
        game.del_butn()
        if self.cue >= self.acr:
            self.cue -= self.acr
            self.rsn += 1
            self.rea += 1
            self.acr = self.acr * self.rea  # required
            self.xpn.config(text=f"XP for next level:\n {self.acr}")
            self.kph.config(text=f"Cultivation Xp: \n{self.cue:.0f}")
            if 1 <= self.rea <= 9:
                self.step = "Qi Gathering"
            elif 10 <= self.rea <= 18:
                self.step = "Foundation Establishment"
            elif 19 <= self.rea <= 27:
                self.step = "Core Formation"
            elif 28 <= self.rea <= 36:
                self.step = "Nascent Soul"
            elif 37 <= self.rea <= 45:
                self.step = "Soul Formation"
            elif 46 <= self.rea <= 54:
                self.step = "Void Refinement"
            if self.rsn == 10:
                self.output.insert(tk.END, "You advance to the next realm\n")
                self.rsn = 1
            self.output.insert(tk.END, f"Your cultivation increased and reached the {self.rsn} of {self.step}\n")
        else:
            self.output.insert(tk.END, f"You need {self.acr} Xp but you only have {self.cue}\n")
        self.xpn.config(text=f"XP for next level:\n {self.acr}")
        self.cp = self.rea * 100
        self.kph.config(text=f"Cultivation Xp: \n{self.cue:.0f}")
        self.drc.config(text=f"{self.rsn} level of \n{self.step} realm")
        self.cpl.config(text=f"Combat Power:\n {self.cp}")
        self.output.yview(tk.END)

    def loc(self):
        self.loc_sys.col_list_update(self.cur_loc)
        self.loc_sys.create_ui()
        self.loc_sys.workplace(dtp=self.hours)


        #self.output.insert(tk.END, f"As you are in a {self.place} you are able to do:\n")

    def travel(self, t=None, wmove=None, start_call=None):  #this def part was mostly written by ai
        game.del_butn()

        self.map.tag_configure("zero", foreground="green")
        self.map.tag_configure("one", foreground="dark green")
        self.map.tag_configure("two", foreground="gold")
        self.map.tag_configure("three", foreground="white")

        """
        Show map and either:
          - display movement buttons (when wmove is None), or
          - perform the move (when wmove is 'up'/'down'/'left'/'right' or a visit option).
        t is used to control special visit-menu behaviour (original code used t==0).
        """

        # --- Ensure button flag attributes exist (safe checks) ---
        for i in range(1, 5):
            if not hasattr(self, f"bt{i}"):
                setattr(self, f"bt{i}", 0)
            if not hasattr(self, f"butt{i}"):
                setattr(self, f"butt{i}", None)

        # --- Ensure we have a persistent map for the player ---
        if not hasattr(self, "current_map") or getattr(self, "current_map") is None:
            if start_call == 1:
                Map_generator(1,1,1,1,1,1).generate()

            self.current_map = Map()
            self.current_map.load_map(filename="generated_map.txt")
            self.cur_loc = self.current_map.find_player()


        # --- Clean up any old buttons to avoid duplicates (safe getattr) ---
        for i in range(1, 5):
            if getattr(self, f"bt{i}", 0) == 1:
                btn = getattr(self, f"butt{i}", None)
                if btn is not None:
                    try:
                        btn.destroy()
                    except Exception:
                        pass
                setattr(self, f"bt{i}", 0)
                setattr(self, f"butt{i}", None)

        if start_call == 1:

            for line in self.current_map.display_map():
                for ch in line:
                    if ch == "0":
                        self.map.insert(tk.END, ch, "zero")
                    elif ch == "1":
                        self.map.insert(tk.END, ch, "one")
                    elif ch == "2":
                        self.map.insert(tk.END, ch, "two")
                    elif ch == "3":
                        self.map.insert(tk.END, ch, "three")
                    else:
                        self.map.insert(tk.END, ch)
                self.map.insert(tk.END, "\n")

            if int(self.current_map.get_player_terrain()) == 0:
                self.place = "Plains"
            elif int(self.current_map.get_player_terrain()) == 1:
                self.place = "Forest"
            elif int(self.current_map.get_player_terrain()) == 2:
                self.place = "City"
            elif int(self.current_map.get_player_terrain()) == 3:
                self.place = "???"
            self.loc_sys.update_place(self.place)

            self.starting_map_token = 0
        else:

            # If original caller asked t==0, show visit menu instead of directional buttons.
            if t == 0:
                # destroy directional buttons (we just created them) to show visit options instead
                for i in range(1, 5):
                    if getattr(self, f"bt{i}", 0) == 1:
                        btn = getattr(self, f"butt{i}", None)
                        if btn is not None:
                            try:
                                btn.destroy()
                            except Exception:
                                pass
                        setattr(self, f"bt{i}", 0)
                        setattr(self, f"butt{i}", None)

                self.output.insert(tk.END, "\nYou can visit:\n\n")
                self.output.insert(tk.END, "1 - random Place\n")
                self.output.insert(tk.END, "2 - the village\n")

                # Option 1 and 2 buttons
                self.butt1 = tk.Button(self.root, height=2, width=4, text="1", command=self.rdt1)
                self.butt1.place(x=559, y=340)
                self.bt1 = 1

                self.butt2 = tk.Button(self.root, height=2, width=4, text="2", command=self.rdt2)
                self.butt2.place(x=629, y=340)
                self.bt2 = 1

                # Option 3 (requires rwsi > 25)
                if getattr(self, "rwsi", 0) > 25:
                    self.output.insert(tk.END, "3 - sect middle\n")
                    self.butt3 = tk.Button(self.root, height=2, width=4, text="3", command=self.rdt3)
                    self.butt3.place(x=559, y=380)
                    self.bt3 = 1

                # Option 4 (requires rwsi >= 100)
                if getattr(self, "rwsi", 0) >= 100:
                    self.output.insert(tk.END, "4 - a goldy artifact\n")
                    self.butt4 = tk.Button(self.root, height=2, width=4, text="4", command=self.rdt4)
                    self.butt4.place(x=629, y=380)
                    self.bt4 = 1

            # <<-- PLACE THE RETURN HERE so we only exit when we created buttons (no wmove provided) -->
            if wmove is None:
                self.output.yview(tk.END)
                return
        # nothing to do until the player clicks a button

        # If we get here, wmove is not None so perform the move

        # --- If a movement (wmove) was provided, perform it ---


        if wmove is not None and self.btc > 0:
            move_result = self.current_map.move_player(wmove)

            self.map.delete("1.0", tk.END)
            for line in self.current_map.display_map():
                for ch in line:
                    if ch == "0":
                        self.map.insert(tk.END, ch, "zero")
                    elif ch == "1":
                        self.map.insert(tk.END, ch, "one")
                    elif ch == "2":
                        self.map.insert(tk.END, ch, "two")
                    elif ch == "3":
                        self.map.insert(tk.END, ch, "three")
                    else:
                        self.map.insert(tk.END, ch)
            game.time(self.btc)

            self.cur_loc = self.current_map.find_player()

            try:
                self.current_map.save_map("Main_Map.txt")
            except Exception:
                self.output.insert(tk.END, "Warning: failed to save map.\n")

            self.loc_nr = int(self.current_map.get_player_terrain())

            if int(self.current_map.get_player_terrain()) == 0:
                self.output.insert(tk.END, f"You traveled for {self.btc:.0f} days and arrived in Plains.\n")
                self.place = "Plains"
            elif int(self.current_map.get_player_terrain()) == 1:
                self.output.insert(tk.END, f"You traveled for {self.btc:.0f} and arrived in a Forrest.\n")
                self.place = "Forest"
            elif int(self.current_map.get_player_terrain()) == 2:
                self.output.insert(tk.END, f"You traveled for {self.btc:.0f} and arrived in a City.\n")
                self.place = "City"
            elif int(self.current_map.get_player_terrain()) == 3:
                self.output.insert(tk.END, f"You traveled for 5 days and should not be able to be here.\n")
                self.place = "???"
            self.loc_sys.update_place(self.place)

        else: self.output.insert(tk.END, "To travel you will need to work for at least 1 hour a day\n")

        self.output.yview(tk.END)

    def rdt1(self):
        self.location = "random Place"
        self.bls += 50
        self.output.insert(tk.END, "You are now at a random place\n")
        self.bt1 = 0
        game.del_butn()
        self.output.yview(tk.END)

    def rdt2(self):
        event = random.random()
        self.location = "Village"
        self.output.insert(tk.END, f"You went to the {self.location}\n")
        self.bt2 = 1
        game.del_butn()
        self.bls += 100
        self.output.yview(tk.END)
        #if event > 0.75:
        #   k = random.random()
        #  if k <= 0.5:
        #     self.output.insert(tk.END,"The village is getting attacked currently do you want to help?\n")
        #   self.output.insert(tk.END,"\n")
        #    print("Yes or No?")
        #  l = input("Choice:")
        # if l == "Yes":
        #    r = random.random()
        #   if r <= 0.5:
        #      "You helped kill the bands and the villager thanked you"
        # else:
        #    print("You were unable to do anything against the bandits, but they let you be")
        #        elif l == "No":
        #           print("You leave the village alone,"
        #                " when you came back 1 hour later the village was in ruin and on fire")
        #     else:
        #        print("Not a valid option,"
        #             " please be careful while writing and also look if you write in caps"), game.control()

        #    elif k > 0.5:
        #       print("The village is currently holding a celebration do you wish to join?")
        #      print("")
        #     print("Yes or No?")
        #    o = input("Choice:")
        #   if o == "Yes":
        #      print("You had much fun with the villagers and celebrated deep into the night")
        # elif o == "No":
        #    print("You ignored the celebration and continue with your work alone")
        #        else:
        #           print("Not a valid option,"
        #                " please be careful while writing and also look if you write in caps"), game.control()
        #else:
        #   print("Nothing is currently happening in the village.")

    def rdt3(self):
        self.location = "sect middle"
        self.output.insert(tk.END, f"You are at the {self.location}\n")
        self.bls += 200
        game.del_butn()
        self.output.yview(tk.END)

    def rdt4(self):
        self.location = "godly artifact"
        self.output.insert(tk.END, f"You are at the {self.location}\n")
        self.bls += 1000
        game.del_butn()
        self.output.yview(tk.END)

    def control(self):
        self.cp = self.rea * 100
        while True:
            acr = self.cr * self.rea  # required
            self.acr = acr
            print("")
            print("What do you want to do?")
            print("")
            print("1 Go to a place")
            print("2 Cultivate")
            print("3 try to break through")
            if self.psc == None:
                print("4 join a sect")
            elif self.otu < 1:
                print(f"4 Improve relations with {self.psc}")
            print("5 fight")
            if self.step == "Qi Gathering":
                print("6 improve Spirit Sea")
                self.cp += self.sps
                ch6 = 1  # just means that the realm is this and is used for the choice thing
            elif self.step == "Foundation Establishment":
                print("6 improve quality of Qi")
                self.cp *= self.qq / 100
                ch6 = 2
            elif self.step == "Core Formation":
                print("6 Condense Core")
                self.cp *= self.pc
                ch6 = 3
            elif self.step == "Nascent Soul":
                print("6 Improve Nascent Soul")
                self.cp += self.ins * 1000
                ch6 = 4
            elif self.step == "Soul Formation":
                print("6 expand your domain")
                self.cp *= self.exd
                ch6 = 5
            elif self.step == "Void Refinement":
                print("6 improve Dao Connection")
                self.cp *= self.dac
                ch6 = 6
            print("")
            print(f"Your cultivation is {self.rsn} in the {self.step} realm")
            print(f"Cultivation Xp: {self.cue}")
            print(f"required for next level: {self.acr}")
            print(f"Your Combat Power is {self.cp}")
            d = int(input("Choice:"))

            if d == 1:
                game.travel()

            elif d == 2:
                print("How long do you want to cultivate?")
                print("")
                print("1 10 days")
                print("2 50 days")
                print("3 100 days")
                z = int(input("Choice:"))
                if z == 1:
                    self.ct = 10
                    game.time()
                elif z == 2:
                    self.ct = 50
                    game.time()
                elif z == 3:
                    self.ct = 100
                    game.time()
            elif d == 3:
                game.realms()
            elif d == 4:
                game.sects()
            elif d == 5:
                game.combat()
            elif d == 6:
                sc = random.randrange(10, 50)
                qi = sc / 10
                if ch6 == 1:
                    self.sps += sc
                    print(f"improved your spirit sea by {sc} your spirit sea now has a size of {self.sps}")
                elif ch6 == 2:
                    if self.qq == 100:
                        print("You already have the purest Qi")
                    elif self.qq < 100:
                        self.qq += qi
                        print(f"Your Qi quality improved by {qi} and now has a purity of {self.qq}%")
                        if self.qq >= 100:
                            print("You reached the maximum purity of your Qi")
                            self.qq = 100
                elif ch6 == 3:
                    if self.pc >= 100:
                        print("You already completed your core")
                    elif self.pc < 100:
                        self.pc += qi
                        print(f"Your Core has improved by {qi} and now is to {self.pc} completed")
                        if self.pc >= 100:
                            print("You completed your core")
                            self.pc = 100
                elif ch6 == 4:
                    self.ins += sc
                    print(f"The size of your Nascent Soul increased by {sc} meter"
                          f" and has now reached a height of {self.ins} meter")
                elif ch6 == 5:
                    self.exd += sc
                    print(f"The size of your domain increased by {sc} meter"
                          f"and has now reached a size of {self.exd} meter")
                elif ch6 == 6:
                    self.dac += qi
                    print(f"Your connection with the dao increased by {qi} "
                          f"and has now reached a connection of {self.dac}%")
                    if self.dac >= 100:
                        print("You reached the dao and are now an immortal")
                        print("")
                        print("I hope you liked my game")
                        break

    def inventory(self):
        self.inv.create_ui(self.root,self.user_items,self.coins)

    def cultivate(self, t, c, days):

        if c == 0:
            game.del_butn()
            self.output.insert(tk.END, "How long do you want to cultivate each day?\n")
            self.output.insert(tk.END, "\n")
            self.output.insert(tk.END, "(1) 1 Hour\n")
            self.output.insert(tk.END, "(2) 5 Hours \n")
            self.output.insert(tk.END, "(3) 10 Hours\n")
            self.output.insert(tk.END, "(4) 18 Hours\n")

            self.butt1 = tk.Button(self.root, height=2, width=4, text="1", command=lambda: game.cultivate(1, 1, None))
            self.butt1.place(x=559, y=340)

            self.butt2 = tk.Button(self.root, height=2, width=4, text="2", command=lambda: game.cultivate(5, 1, None))
            self.butt2.place(x=629, y=340)

            self.butt3 = tk.Button(self.root, height=2, width=4, text="3", command=lambda: game.cultivate(10, 1, None))
            self.butt3.place(x=559, y=380)

            self.butt4 = tk.Button(self.root, height=2, width=4, text="4", command=lambda: game.cultivate(18, 1, None))
            self.butt4.place(x=629, y=380)
        elif c == 1:
            game.del_butn()
            self.output.insert(tk.END, f"You decided to cultivate {t} hours a day\n")
            self.dct = t
            self.frt = 24 - self.dct

        elif c == 2:
            try:

                ctpd = self.dct
                dc = self.bls * ctpd * days / 100
                self.cue += dc
                self.kph.config(text=f"Cultivation Xp: \n{self.cue:.0f}")
            except self.dct == 0:
                self.output.insert(tk.END, f"You first need to decide how long you want to cultivate\n")

        self.output.yview(tk.END)

    def event_handler(self):
        pass

    def time(self, days=None):
        self.day,self.month,self.year,self.cue,nhf,self.completed_activity = Timming.time(Timming(self.dct,self.bls,self.cue,self.second,self.minute,self.hour,self.day,self.month,self.year,self.hours),days)
        self.date.config(text=f"{self.day}.{self.month}.{self.year} ")
        self.output.yview(tk.END)
        self.kph.config(text=f"Cultivation Xp: \n{self.cue:.0f}")
        if nhf is True:
            self.output.insert(tk.END, f"To Cultivate you first need to decide how long you want to cultivate\n")
        self.loc_sys.time_update(self.second,self.minute,self.hour, self.day, self.month, self.year,days*24*60*60)
        print(f"cheese{self.completed_activity}")
    def dtime(self,seconds):
        self.second,self.minute,self.hour, self.day, self.month, self.year,self.completed_activity = Timming.dtime(Timming(self.dct, self.bls, self.cue, self.second, self.minute, self.hour, self.day, self.month, self.year,self.hours),seconds)
        print(f"{self.second,self.minute,self.hour}")
        self.date.config(text=f"{self.day}.{self.month}.{self.year} ")
        self.loc_sys.time_update(self.second,self.minute,self.hour, self.day, self.month, self.year,seconds)
        print(f"cheese{self.completed_activity}")
    def time_manager(self):  # for time managment system #no idea how i will get this to work
        self.time_manager_overlay = tk.Toplevel(self.root)
        self.time_manager_overlay.transient(self.root)  # associate with root
        self.time_manager_overlay.grab_set()  # make it modal (blocks background)
        self.time_manager_overlay.overrideredirect(True)  # remove window decorations

        # match geometry to root (works if root isn't moved between calls)
        x = self.root.winfo_rootx()
        y = self.root.winfo_rooty() + 450
        w = self.root.winfo_width()
        h = self.root.winfo_height() - 450
        self.time_manager_overlay.geometry(f"{w}x{h}+{x}+{y}")
        self.root.bind("<Escape>", lambda e: game.close_time_manager())
        exit_btn = tk.Button(self.time_manager_overlay, text="X", command=lambda: self.close_time_manager())
        exit_btn.pack(side=tk.TOP, anchor="ne")

        self.rect_ids = [None] * 24

        self.group_buttons = []
        for i, g in enumerate(self.Activities):
            btn = tk.Button(
                self.time_manager_overlay, text=g['name'], relief=tk.RAISED,
                command=lambda i=i: self.select_group(i),
                pady=6, width=8

            )
            btn.place(x=50 + i * 110, y=10, )
            self.group_buttons.append(btn)

            #i give up from here on onwards is danger expect for the close def thats great.

        canvas_frame = tk.Frame(self.time_manager_overlay,height=200)
        canvas_frame.pack(side=tk.TOP,fill=tk.X, pady=25)
        canvas_frame.pack_propagate(False)

        self.canvas = tk.Canvas(canvas_frame, highlightthickness=0)
        self.canvas.pack(fill=tk.BOTH, expand=True)
        self._draw_hours()

            # Bindings for mouse events
        self.canvas.bind("<Button-1>", self._on_left_click)
        self.canvas.bind("<B1-Motion>", self._on_left_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_left_release)

        self.select_group(self.selected_group)

    def close_time_manager(self):
        if self.dea <= 1 or self.dsn > 0:
            self.output.insert(tk.END, f"You need 2 hour a day to eat as well as 6 hours of sleep a day\n")
        else:
            self.time_manager_overlay.grab_release()
            self.time_manager_overlay.destroy()
            self.root.focus_set()
        Timming.get_time_plan(Timming(self.dct, self.bls, self.cue, self.second, self.minute, self.hour, self.day, self.month, self.year,self.hours),self.hours)
        self.output.yview(tk.END)


    def select_group(self, index):
                self.selected_group = index
                # Visual feedback
                for i, btn in enumerate(self.group_buttons):
                    if i == index:
                        btn.config(relief=tk.SUNKEN, bd=3)
                    else:
                        btn.config(relief=tk.RAISED, bd=1)

    def _draw_hours(self):
                HOUR_DEFAULT = "#4a4a4a"  # default hour box color
                self.canvas.delete("all")
                w = 700
                h = 72
                left_col_w = 0
                top_padding = 1
                hour_strip_h = 100

                # Hour numbers header (0..23)
                usable_w = max(600, w - left_col_w - 25)
                hour_w = usable_w / 24.0
                start_x = left_col_w + 10
                y0 = top_padding + 6

                self.dct = 0
                self.dwt = 0
                self.dft = 2
                self.dsn = 6
                self.dea = 0
                for i in range(24):

                    x1 = start_x + i * hour_w
                    x2 = x1 + hour_w - 2
                    # hour background rect
                    rect = self.canvas.create_rectangle(x1, y0 + 24, x2, y0 + 24 + hour_strip_h,
                                                        fill=HOUR_DEFAULT, outline="#222", width=1)
                    self.rect_ids[i] = rect
                    # store tag for lookup
                    self.canvas.tag_bind(rect, '<Enter>', lambda e, idx=i: None)

                    # draw hour number above
                    self.canvas.create_text((x1 + x2) / 2, y0, text=str(i), fill="#ddd")

                    # colored overlay if assigned
                    if self.hours[i] != -1:
                        col = self.Activities[self.hours[i]]['color']
                        # put a smaller rect on top so outline remains
                        self.canvas.create_rectangle(x1 + 1, y0 + 25, x2 - 1, y0 + 24 + hour_strip_h - 1, fill=col,
                                                     outline="")

                #self.btc = 5 * 24 / self.dwt  # base travel cost time
                #self.dct = int(0)  # daily cultivation time
                #self.place = None  # player location
                #self.dft = int(2)  # daily free time need
                #self.dsn = int(6)  # daily sleep need
                #self.dwt = int(0)  # daily work time

                for hpd in self.hours:
                    if hpd == 0:
                        self.dct += 1
                    elif hpd == 1:
                        self.dwt += 1
                        self.btc = 5 * 24 / self.dwt
                    elif hpd == 2:
                        self.dft -= 1
                    elif hpd == 3:
                        self.dsn -= 1
                    elif hpd == 4:
                        self.dea += 1
                print(self.hours)

    def _redraw(self):
                # redraw on resize
                self._draw_hours()

    def _hour_index_from_xy(self, x, y):
                # compute which hour box the x,y falls into
                left_col_w = 0
                start_x = left_col_w + 10
                w = self.canvas.winfo_width()
                usable_w = max(600, w - left_col_w - 25)
                hour_w = usable_w / 24.0
                if x < start_x:
                    return None
                rel = (x - start_x) / hour_w
                idx = int(rel)
                if 0 <= idx < 24:
                    return idx
                return None

    def _paint_hour(self, idx, group_idx):
                if idx is None:
                    return
                # update model
                self.hours[idx] = group_idx
                # update canvas: redraw the small overlay rect on top of the hour rectangle
                # To keep things simple, just call _draw_hours which re-renders everything
                self._draw_hours()

    def _clear_hour(self, idx):
                if idx is None:
                    return
                self.hours[idx] = -1
                self._draw_hours()

            # Mouse handlers
    def _on_left_click(self, event):
                idx = self._hour_index_from_xy(event.x, event.y)
                if idx is None:
                    return
                self._dragging = True
                self._last_painted = idx
                self._paint_hour(idx, self.selected_group)

    def _on_left_drag(self, event):
                if not self._dragging:
                    return
                idx = self._hour_index_from_xy(event.x, event.y)
                if idx is None or idx == self._last_painted:
                    return
                self._last_painted = idx
                self._paint_hour(idx, self.selected_group)

    def _on_left_release(self, event):
                self._dragging = False
                self._last_painted = None

        #self.frt


game = Game()
game.window()
