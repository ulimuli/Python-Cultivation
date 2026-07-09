#Folium: Interactive mapping with Leaflet.js under the hood. Great for creating web-based maps

#Geopandas: Extends Pandas to allow spatial operations. Useful for handling geographic data and creating static maps.

#Basemap: Matplotlib toolkit for plotting 2D data on maps. Good for basic mapping but less feature-rich compared to newer options.

#Plotly: Offers a variety of interactive plots, including maps. plotly.express makes it easy to create choropleth maps.

#Cartopy: Matplotlib toolkit for cartography and geospatial data visualization. Useful for creating various map projections.


from opensimplex import OpenSimplex
import numpy as np
import random


class Map_generator():

    def __init__(self,
                 width,
                 height,
                 resources,
                 loc_locations,
                 cities,
                 terrain_weights):
        self.width = width
        self.height = height
        self.resources = resources
        self.loc_locations = loc_locations
        self.cities = cities
        self.terrain_weights = terrain_weights


    def generate(self):


        self.width = 200
        self.height = 200

        world = np.zeros((self.height, self.width), dtype=int)

        noise = OpenSimplex(seed=random.randint(0, 1000000))

        scale = 5.0  # bigger

        for y in range(self.height):
            for x in range(self.width):

                n = noise.noise2(x/scale, y/scale)
                # Forest
                if n > 0:
                    world[y][x] = 1
                # Plains
                else:
                    world[y][x] = 0

        world[0, :] = 3
        world[-1, :] = 3
        world[:, 0] = 3
        world[:, -1] = 3
        player_loc_height =  random.randint(0,self.height)
        player_loc_width = random.randint(0, self.width)
        world[player_loc_height,player_loc_width] = 9

        with open("generated_map.txt", "w") as f:
            for row in world:
                f.write("".join(str(tile) for tile in row) + "\n")

    def resource_generator(self):
        pass