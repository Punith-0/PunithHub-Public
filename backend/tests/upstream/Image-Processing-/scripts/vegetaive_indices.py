from utils.ansi import RED , GREEN , BOLD , RESET, YELLOW
import cv2
import numpy as np

class VegetationIndices :

    @staticmethod
    def nir(image) :
        return len(image.shape) == 3 and image.shape[2] >= 4

    @staticmethod
    def compute_ndvi(image) :
        
        image = image.astype(float)

        if len(image.shape) != 3 :
            raise ValueError(f"{RED}Input image must be a color image (3 channels){RESET}")
        if VegetationIndices.nir(image) :
            print(f"{GREEN}NIR channel detected. Using the 4th channel for NIR NDVI.{RESET}")
            b , g , r , nir = cv2.split(image)
            up = nir - r
            down = nir + r + 1e-5
        else :
            print(f"{RED}Using RGB for NDVI approximation{RESET}")
            b , g , r = cv2.split(image)
            up = g -r
            down = g +r +1e-5
        return (up/down)
    
    @staticmethod
    def compute_gndvi(image):
        
        image = image.astype(float)

        if len(image.shape) != 3 :
            raise ValueError(f"{RED}Input image must be a color image (3 channels){RESET}")
        if VegetationIndices.nir(image) :
            print(f"{GREEN}NIR channel detected. Using the 4th channel for NIR GNDVI.{RESET}")
            b , g , r , nir = cv2.split(image)
            up = nir - g
            down = nir + g + 1e-5
        else :
            print(f"{RED}Using RGB for GNDVI approximation{RESET}")
            b , g , r = cv2.split(image)
            up = g - r
            down = g + r +1e-5
        ndvi = (up/down)
        ndvi = cv2.GaussianBlur(ndvi, (5, 5), 0)
        return ndvi
    
    @staticmethod
    def compute_savi(image , L = 0.5) :
        
        image = image.astype(float)

        if len(image.shape) != 3 :
            raise ValueError(f"{RED}Input image must be a color image (3 channels){RESET}")

        if VegetationIndices.nir(image) :
            print(f"{GREEN}NIR channel detected. Using the 4th channel for SAVI.{RESET}")
            b , g , r , nir = cv2.split(image)
            up = nir - r
            down = nir + r + L + 1e-5
        else :
            print(f"{RED}Using RGB for SAVI approximation{RESET}")
            b , g , r = cv2.split(image)
            up = g - r
            down = g + r + L + 1e-5

        return (1 + L) * (up/down)


    @staticmethod
    def compute_msavi(image) :

        image = image.astype(float)

        if len(image.shape) != 3 :
            raise ValueError(f"{RED}Input image must be a color image (3 channels){RESET}")

        if VegetationIndices.nir(image) :
            print(f"{GREEN}NIR channel detected. Using the 4th channel for MSAVI.{RESET}")
            b , g , r , nir = cv2.split(image)
            msavi = (2 * nir + 1 - np.sqrt((2 * nir + 1)**2 - 8 * (nir - r))) / 2
        else :
            print(f"{RED}Using RGB for MSAVI approximation{RESET}")
            b , g , r = cv2.split(image)
            msavi = (2 * g + 1 - np.sqrt((2 * g + 1)**2 - 8 * (g - r))) / 2

        return msavi


    @staticmethod
    def compute_evi(image):

        image = image.astype(float)

        if len(image.shape) != 3 :
            raise ValueError(f"{RED}Input image must be a color image (3 channels){RESET}")

        if VegetationIndices.nir(image) :
            print(f"{GREEN}NIR channel detected. Using SAFE EVI.{RESET}")
            b , g , r , nir = cv2.split(image)
            nir = nir / (nir.max() + 1e-5)
            r   = r   / (r.max() + 1e-5)
            b   = b   / (b.max() + 1e-5)
            numerator   = nir - r
            denominator = nir + 6*r - 7.5*b + 1.0
            evi = 2.5 * (numerator / (denominator + 1e-5))
            evi = np.clip(evi , -1 , 1)

        else :
            print(f"{RED}Using RGB approximation for EVI{RESET}")
            b , g , r = cv2.split(image)
            g = g / (g.max() + 1e-5)
            r = r / (r.max() + 1e-5)
            evi = (g - r) / (g + r + 1e-5)
            evi = np.clip(evi , -1 , 1)

        return evi

    @staticmethod
    def compute_ndwi(image) :

        image = image.astype(float)

        if len(image.shape) != 3 :
            raise ValueError(f"{RED}Input image must be a color image (3 channels){RESET}")

        if VegetationIndices.nir(image) :
            print(f"{GREEN}NIR channel detected. Using the 4th channel for NDWI.{RESET}")
            b , g , r , nir = cv2.split(image)
            ndwi = (g - nir) / (g + nir + 1e-5)
        else :
            print(f"{RED}Using RGB for NDWI approximation{RESET}")
            b , g , r = cv2.split(image)
            ndwi = (g - r) / (g + r + 1e-5)

        return ndwi

    @staticmethod
    def compute_ndmi(image) :

        image = image.astype(float)
        if len(image.shape) != 3 :
            raise ValueError(f"{RED}Input image must be a color image (3 channels){RESET}")

        if VegetationIndices.nir(image) :
            print(f"{YELLOW}Approximating NDMI (no SWIR band available){RESET}")
            b , g , r , nir = cv2.split(image)
            ndmi = (nir - r) / (nir + r + 1e-5)
        else :
            b , g , r = cv2.split(image)
            ndmi = (g - r) / (g + r + 1e-5)

        return ndmi
    
    @staticmethod
    def normalize_index(index) :
        normalize = cv2.normalize(index , None , 0 , 255 , cv2.NORM_MINMAX)
        return normalize.astype(np.uint8)
    
    @staticmethod
    def enhance_index(index):
        normalized = VegetationIndices.normalize_index(index)
        enhanced = cv2.equalizeHist(normalized)
        return enhanced


    @staticmethod
    def get_statistics(index):
        return {"min": float(np.min(index))  ,
            "max": float(np.max(index )),
            "mean": float(np.mean(index) ) ,
            "std": float(np.std(index))}
