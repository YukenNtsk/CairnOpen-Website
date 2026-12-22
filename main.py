import shutil
import pandas as pd
import os
import numpy as np
import streamlit as st
from simulateur import Project, adr_to_coord



st.title("CairnOpen Optimiseur de Panneaux Photovoltaïques")

st.write("Cet outil permet d'optimiser votre installation de panneaux solaires.")

st.subheader("Adresse de votre installation")

adr = st.text_input("Adresse de votre installation", placeholder="123 Boulevard Saint Michel", label_visibility="collapsed")
if adr:
	result_adr = adr_to_coord(adr)

	if result_adr is None:
		st.error("❌ Adresse introuvable.")
	else:
		st.success("✅ Adresse trouvée.")


st.subheader("Avez vous un chauffage électrique ?")

chauf = st.selectbox("Avez vous un chauffage électrique ?", ["Oui", "Non"], label_visibility="collapsed") == "Oui"


st.subheader("Quelle est votre consommation électrique annuelle (en kWh) ?")
consoinput = st.radio("consoinput", ["Slider", "Inscrire"], horizontal=True, label_visibility="collapsed")

if consoinput == "Slider":
	conso = st.slider("Quelle est votre consommation électrique annuelle (en kWh)", 0, 10_000, label_visibility="collapsed")
else:
	conso = st.text_input("Quelle est votre consommation électrique annuelle (en kWh)", placeholder="Ex: 7321", label_visibility="collapsed")
	if conso != "":
		try: 
			conso = conso.replace(",",".")
			conso = float(conso)
			if not 0 <= conso:
				st.error("Veuillez indiquer une valeur valide.")
		except:
			st.error("Veuillez indiquer une valeur valide.")

st.subheader("Quelle est la surface maximale sur laquelle des panneaux solaires peuvent être installés (en m^2) ?")
surfinput = st.radio("surfinput", ["Slider", "Inscrire"], horizontal=True, label_visibility="collapsed")

if surfinput == "Slider":
	surf = st.slider("surface", 0, 500, label_visibility="collapsed")
else:
	surf = st.text_input("surface", placeholder="Ex: 20", label_visibility="collapsed")
	if surf != "":
		try: 
			surf = surf.replace(",",".")
			surf = float(surf)
			if not 0 <= surf:
				st.error("Veuillez indiquer une valeur valide.")
		except:
			st.error("Veuillez indiquer une valeur valide.")


st.subheader("Quelle budget pouvez vous allouer à votre installation (en €) ?")
budgetinput = st.radio("budgetinput", ["Slider", "Inscrire"], horizontal=True, label_visibility="collapsed")

if budgetinput == "Slider":
	budget = st.slider("budget", 0, 30_000, label_visibility="collapsed")
else:
	budget = st.text_input("budget", placeholder="Ex: 20", label_visibility="collapsed")
	if budget != "":
		try: 
			budget = budget.replace(",",".")
			budget = float(budget)
			if not 0 <= budget:
				st.error("Veuillez indiquer une valeur valide.")
		except:
			st.error("Veuillez indiquer une valeur valide.")


fac = st.expander("Facultatif")

vol_ch = fac.text_input("Volume du chauffe-eau (en L)", placeholder="Par défaut: 200")
if vol_ch != "":
	try:
		vol_ch = vol_ch.replace(",", ".")
		vol_ch = float(vol_ch)
		if not 0 <= vol_ch:
			st.error("Veuillez indiquer une valeur valide.")
	except:
		st.error("Veuillez indiquer une valeur valide.")
else:
	vol_ch = 200

inclinaison = fac.text_input("Inclinaison (en degrés)", placeholder="Par défaut: 30")
if inclinaison != "":
	try:
		inclinaison = inclinaison.replace(",", ".")
		inclinaison = float(inclinaison)
		if not 0 <= inclinaison <= 90:
			st.error("Veuillez indiquer une valeur valide.")
	except:
		st.error("Veuillez indiquer une valeur valide.")
else:
	inclinaison = 30



direc = fac.text_input("Direction des panneaux (en ° par rapport à )", placeholder="Par défaut: 0")
if direc != "":
	try:
		direc = direc.replace(",", ".")
		direc = float(direc)
		if not 0 <= direc < 360:
			st.error("Veuillez indiquer une valeur valide.")
	except:
		st.error("Veuillez indiquer une valeur valide.")
else: 
	direc = 0



st.subheader("Réaliser la simulation sur (en années):")
timeinput = st.radio("timeinput", ["Slider", "Inscrire"], horizontal=True, label_visibility="collapsed")

if timeinput == "Slider":
	time = st.slider("time", 1, 10, label_visibility="collapsed")*24*365
else:
	time = st.text_input("time", placeholder="Ex: 3", label_visibility="collapsed")
	if time != "":
		try: 
			time = time.replace(",",".")
			time = float(time)*24*365
			if not 0 <= time:
				st.error("Veuillez indiquer une valeur valide.")
		except:
			st.error("Veuillez indiquer une valeur valide.")


if st.button("Optimiser !"):
	app = Project("results", "data", "model.json")
	app.donnees_utilisateur(adr, chauf, conso, surf, budget, vol_ch, inclinaison, direc)

	app.charger_profils_fichier("conso_unitaire.csv")   # dossier à changer avec des "vraies" données
	app.charger_profils_fichier("ensoleillement.csv") #idem
	app.charger_profils_fichier("conso_eau_chaude.csv")
	
    # régler l'horizon de simulation (composant "Cairn" = SimulationControl)
	simu = app.problem.get_simulation_control()
	simu.set_setting_value("FutureSize", time)      # test sur 1 an
	print("Horizon :", simu.get_setting_value("FutureSize"), "heures")

	
	tea = app.problem.get_tech_eco_analysis()
	print("Modèle éco :", "OptimNPV,", "NbYear =", tea.get_setting_value("NbYear"))


    #sauvegarde, initialisation, résolution
	app.problem.save_study("model.json") 

	status = app.problem.run(app.simuPath)
	print(f"Status du run : {status}")

    #exploiter les résultats
	batterie = app.problem.get_component("batterie")
	st.write(f"Capacité optimale batterie : {batterie.get_indicator_value("Storage Optimal Capacity", "PLAN")}")
	onduleur = app.problem.get_component("Onduleur")
	st.write(f"Taille installée onduleur : {onduleur.get_indicator_value("Installed Optimal Size", "PLAN")}")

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
	st.line_chart(df, x="heure")