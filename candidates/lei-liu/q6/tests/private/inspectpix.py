from PIL import Image
import numpy as np
def load(n):return np.array(Image.open(n+'.jpg').convert('RGB'),float)
