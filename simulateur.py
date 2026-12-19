from cairnopen import *
import os
import shutil
import pandas as pd
import requests
from urllib.parse import quote

def adr_to_coord(adresse: str) -> tuple[float, float] | None:
    adresse = quote(adresse)
    """
    Prend une adresse(str) et renvoie (latitude, longitude).
    Renvoie None si l'adresse est introuvable.
    """
    url = "https://data.geopf.fr/geocodage/search?q="+adresse+"&autocomplete=1&index=address&limit=10&returntruegeometry=false"
    
    response = requests.get(url)
    data = response.json()
    
    # Si un résultat existe, on extrait les coordonnées au format GeoJSON [lon, lat]
    if data["features"]:
        lon, lat = data["features"][0]["geometry"]["coordinates"]
        return (lat, lon)
        
    return None

class Project():
    def __init__(self, results, data, simuFile):
        app_home = os.getcwd()

        self.simuPath = os.path.join(app_home, results) # dossier où seront stockés les résultats de simulation
        self.dataPath = os.path.join(app_home, data)    # dossier contenant les données

        if not os.path.exists(self.simuPath):
            # shutil.rmtree(self.simuPath)
            os.makedirs(self.simuPath)

        self.simuFull = os.path.join(self.simuPath, simuFile)
        shutil.copy(os.path.join(self.dataPath, simuFile), self.simuFull)

        # charger l'étude
        self.cairn_instance = CairnAPI(True)
        self.problem = self.cairn_instance.read_study(self.simuFull)

    #Code pour générer le profil de production électrique des panneaux
    def get_annual_tilted_irradiance_average(
        self, lat: float, lon: float, inclinaison: float = 30, direction: float = 0, rendement = 0.23
    ) -> pd.DataFrame:
        """Calcule le profil moyen annuel heure par heure (365 jours x 24h) de l'irradiance
        captée par un panneau incliné/orienté, basé sur les données 2020-2025.
        :param lat: Latitude (ex: 48.8566)
        :param lon: Longitude (ex: 2.3522)
        :param tilt: Inclinaison du panneau en degrés (ex: 30, valeur la plus commune)
        :param azimuth: Orientation du panneau (0 = Sud, -90 = Est, 90 = Ouest) (orientation plein sud est la plus obtimale)
        :param rendement : Rendement de la conversion entre la puissance solaire reçue et la puissance électrique fournit (23% de rendement est la pour notre panneau)
        :return: DataFrame avec la moyenne horaire sur 1 an (G_panneau_W_m2)
        """
        # 1. Requête API Open-Meteo avec la variable global_tilted_irradiance
        url = "https://archive-api.open-meteo.com/v1/archive"
        params = {
            "latitude": lat,
            "longitude": lon,
            "start_date": "2020-01-01",
            "end_date": "2025-12-31",
            "hourly": ["global_tilted_irradiance"],
            "tilt": inclinaison,
            "azimuth": direction,
            "timezone": "Europe/Paris",
        }
        res = requests.get(url, params=params)
        res.raise_for_status()

        # 2. Construction du DataFrame
        df = pd.DataFrame(res.json()["hourly"])
        df["time"] = pd.to_datetime(df["time"])

        # 3. Extraction des composantes temporelles
        df["month"] = df["time"].dt.month
        df["day"] = df["time"].dt.day
        df["hour"] = df["time"].dt.hour

        # 4. Calcul de la moyenne sur 2020-2025 pour chaque créneau (Mois, Jour, Heure)
        result_df = (
            df.groupby(["month", "day", "hour"])[["global_tilted_irradiance"]]
            .mean()
            .reset_index()
        )

        # 5. Tri chronologique sur l'année complète (utilisation de 2024 pour gérer le 29 février)
        result_df["temp_date"] = pd.to_datetime(
            result_df.assign(year=2024)[["year", "month", "day", "hour"]]
        )
        result_df = (
            result_df.sort_values("temp_date")
            .drop(columns=["temp_date"])
            .reset_index(drop=True)
        )

        # 6. Renommage des colonnes
        result_df.rename(
            columns={
                "month": "Mois",
                "day": "Jour",
                "hour": "Heure",
                "global_tilted_irradiance": "G_panneau_W_m2",
            },
            inplace=True,
        )

        #suppression de la data du 29 février
        mask = ((result_df["Mois"] == 2) & (result_df["Jour"] == 29)) == False     
        result_df = result_df[mask]
        result_df = result_df.reset_index(drop=True)
        
        #modification du tableau pour correspondre au format Cairn
        Misenforme_df = result_df[["Heure","G_panneau_W_m2"]] 
        Misenforme_df["Heure"] = 3600*(Misenforme_df.index+1) #Misenforme_df["Heure"]*3600
        Misenforme_df["G_panneau_W_m2"] = Misenforme_df["G_panneau_W_m2"]/(10**6)
        Misenforme_df = Misenforme_df.rename(columns={"Heure": "Secondes"})
        Misenforme_df = Misenforme_df.rename(columns={"G_panneau_W_m2": "Gélec_panneau_MW_m2"})
        Misenforme_df["Gélec_panneau_MW_m2"] = Misenforme_df["Gélec_panneau_MW_m2"]*rendement
        
        #création des 4 premières colonnes
        entête = {          
        "Secondes": ["Time","01/01/2023  00:00:00", "s", "true"], 
        "Gélec_panneau_MW_m2": ["PV.ProdElecParM2","Production PV par m2 de panneau centre France", "MW/m2", "true"],
        }

        entête_df = pd.DataFrame(entête)
        Misenforme_df = pd.concat((entête_df,Misenforme_df), ignore_index=True)
        return Misenforme_df


    # Code pour actualiser les valeurs donnés par l'utilisateur
    def donnees_utilisateur(self, c_postal, chauffage_elec: bool, conso_elec_an: float, surf_max:float, budget:float, vol_chauffe_eau: float = 200, inclinaison: float = 30, direction: float = 0):
        bus_budget = self.problem.get_bus("Bus_budget")
        bus_budget.set_setting_value("MaxConstraintBusValue", budget)

        panneau = self.problem.get_component("Panneau photovoltaïque")
        panneau.set_setting_value("Weight",-surf_max)
        conso_tot = self.problem.get_component("Consommation éléctrique")
        conso_chauffe_eau = self.problem.get_component("Consommation eau chaude")

        if chauffage_elec:
            # Si le chauffage est électrique le chauffe-eau représentera 15% de la consommation d'électricité
            conso_tot.set_setting_value("Weight", conso_elec_an*0.001*0.85) # Conversion kWh en MWh
            conso_chauffe_eau.set_setting_value("Weight",conso_elec_an*0.001*0.15)
        else:
            # Sinon ce sera 30%
            conso_tot.set_setting_value("Weight", conso_elec_an*0.001*0.70)
            conso_chauffe_eau.set_setting_value("Weight",conso_elec_an*0.001*0.30)

        chauffe_eau = self.problem.get_component("Chauffe-eau")
        chauffe_eau.set_setting_value("MaxEsto",0.0000465*vol_chauffe_eau) #Conversion de la taille en litre en équivalent batterie (pour deltaT = 40 degrès)
        (lat,lon) = adr_to_coord(c_postal)
        self.get_annual_tilted_irradiance_average(lat, lon, inclinaison, direction).to_csv(os.path.join(self.dataPath, "ensoleillement.csv"),sep = ";",index = False,header=False)


    # les profils temporels (timeseries)
    def charger_profils_fichier(self, fichier_csv): #profils déjà regroupés dans un fichier CSV de timeseries
        self.problem.add_timeseries(os.path.join(self.dataPath, fichier_csv))

if __name__ == "__main__":
    app = Project("results", "data", "model.json")

    print("test")

    app.donnees_utilisateur("75001", True, 10_000, 20, 30000)

    app.charger_profils_fichier("conso_unitaire.csv")   # dossier à changer avec des "vraies" données
    app.charger_profils_fichier("ensoleillement.csv") #idem
    app.charger_profils_fichier("conso_eau_chaude.csv")

    # régler l'horizon de simulation (composant "Cairn" = SimulationControl)
    simu = app.problem.get_simulation_control()
    simu.set_setting_value("FutureSize", 8760)      # test sur 1 an
    print("Horizon :", simu.get_setting_value("FutureSize"), "heures")

    '''
    #paramétrer les composants clés (noms exacts tels qu'ils apparaissent dans le JSON)
    onduleur = app.problem.get_component("Onduleur")
    onduleur.set_setting_value("Efficiency", 0.96) # Onduleur : rendement (Efficiency=1 par défaut dans l'étude)

    # Batterie : SOC initial 50 %, pas de pertes (Eta=1, KLoss=0 par défaut)
    batterie = app.problem.get_component("batterie")
    batterie.set_setting_value("InitSOC", 0.5)

    # Réseau : prix constants (Buy=200, Sell=11)
    reseau_achat = app.problem.get_component("Réseau Enedis (éjection)")    
    reseau_vente = app.problem.get_component("Réseau Enedis (injection)")   
    print("Prix achat :", reseau_achat.get_setting_value("ConstantBuyPrice"))
    print("Prix vente :", reseau_vente.get_setting_value("ConstantSellPrice"))
    '''

    #analyse technico-économique (composant "TecEco") 
    tea = app.problem.get_tech_eco_analysis()
    print("Modèle éco :", "OptimNPV,", "NbYear =", tea.get_setting_value("NbYear"))


    #sauvegarde, initialisation, résolution
    app.problem.save_study("model.json") 

    status = app.problem.run(app.simuPath)
    print("Statut du run :", status)

    #exploiter les résultats
    batterie = app.problem.get_component("batterie")
    print("Capacité optimale batterie :", batterie.get_indicator_value("Storage Optimal Capacity", "PLAN"))
    onduleur = app.problem.get_component("Onduleur")
    print("Taille installée onduleur :", onduleur.get_indicator_value("Installed Optimal Size", "PLAN"))

    #flux horaires : charge/décharge de la batterie, production PV, flux réseau
    charge     = batterie.get_var_value("ChargeFlow")      
    decharge   = batterie.get_var_value("DischargeFlow")

    reseau_achat = app.problem.get_component("Réseau Enedis (éjection)")
    achat = reseau_achat.get_var_value("GridFlow")

    reseau_vente = app.problem.get_component("Réseau Enedis (injection)")
    vente = reseau_vente.get_var_value("GridFlow")

    df = pd.DataFrame({
        "heure": range(len(achat)),
        "achat_MW": achat,
        "vente_MW": vente,
        "charge_batt": charge,
        "decharge_batt": decharge,
    })
    df.to_csv(os.path.join(app.simuPath, "bilan_horaire.csv"),
            sep=";", decimal=".", index=False)
    print(df.head(24))
    print("Résultats exportés dans :", app.simuPath)

    # bien de moyenner sur 5 ans pour voir