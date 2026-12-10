"""25 supplied mission requirements + 5 explicitly Codex-authored original concepts.
These are concept specifications, not claims about qualified flight hardware.
The runtime planning agent may revise them with an auditable design record.
"""
from pathlib import Path
import json,math
R=Path(__file__).resolve().parent.parent
rows=[
('voyager-pathfinder','Voyager Pathfinder','jupiter','flyby',820,180,'monopropellant',225,22,0,470,2.8,'Heliosphere plasma, dust and magnetometer'),
('aurora','Aurora Field Mapper','jupiter','flyby',410,90,'cold-gas',65,2,0,180,3.5,'Jovian magnetic-field transect'),
('odyssey','Odyssey Gravity Scout','jupiter','flyby',1260,440,'bipropellant',325,900,0,650,4.2,'Gravity-assist and navigation experiment'),
('echo','Echo Deep-Space Relay','jupiter','flyby',620,150,'monopropellant',230,50,0,450,3.2,'Deep-space communications and occultation'),
('faraday','Faraday Plasma Explorer','jupiter','capture',780,1800,'cryogenic-concept',445,18000,0,700,4.8,'Long-duration Jovian plasma monitoring'),
('ares','Ares Atmosphere Observer','mars','capture',340,650,'bipropellant',335,8000,1800,0,.9,'High Mars orbit atmosphere and escape'),
('redshift','Redshift Mars Flyby','mars','flyby',115,35,'cold-gas',70,1,600,0,.8,'Compact spectrometer technology demonstrator'),
('mosaic','Mosaic Mars Mapper','mars','capture',620,1150,'cryogenic-concept',440,14000,3600,0,1.5,'Regional multispectral observation'),
('photon','Photon Mars Relay','mars','flyby',230,75,'monopropellant',220,35,2200,0,1.2,'Optical deep-space communications'),
('vesper','Vesper Venus Explorer','venus','flyby',320,110,'bipropellant',320,700,1700,0,.6,'Cloud chemistry remote sensing'),
('cloudline','Cloudline Radar Scout','venus','flyby',900,260,'bipropellant',330,1200,4500,0,.9,'Radar and cloud dynamics flyby'),
('morningstar','Morningstar Occultation','venus','flyby',180,45,'cold-gas',65,3,900,0,1.3,'Atmospheric radio occultation'),
('hermes-solar','Hermes Mercury Scout','mercury','flyby',270,100,'monopropellant',225,80,2400,0,.6,'Mercury exosphere and solar environment'),
('cinder','Cinder Thermal Explorer','mercury','flyby',540,220,'bipropellant',335,1000,4200,0,1.1,'Thermal protection and surface radiometry'),
('ringlight','Ringlight Saturn Survey','saturn','flyby',760,260,'bipropellant',330,1200,0,650,7,'Ring structure and dust remote sensing'),
('titan-watch','Titan Watch Relay','saturn','flyby',480,160,'monopropellant',230,80,0,480,8,'Saturn system communications experiment'),
('chronos','Chronos Outer-Planet Scout','saturn','flyby',1500,500,'bipropellant',340,2500,0,900,6,'Outer-system navigation and spectroscopy'),
('icebound','Icebound Uranus Scout','uranus','flyby',700,250,'bipropellant',330,1600,0,650,12,'Ice-giant atmospheric remote sensing'),
('bluefrontier','Blue Frontier Neptune Probe','neptune','flyby',940,350,'bipropellant',335,2000,0,850,14.2,'Neptune system flyby investigation'),
('solstice','Solstice Solar Observatory','sun','electric',420,90,'hall-effect',1800,.18,5500,0,0,'Inner-heliosphere electric-propulsion survey'),
('arc','Arc Electric Cargo Demonstrator','sun','electric',1700,420,'gridded-ion',3200,.34,14000,0,0,'Outward electric cargo spiral'),
('kite','Kite Light-Sail Pathfinder','sun','sail',85,5,'solar-sail',0,0,650,0,0,'Photon-pressure outward spiral'),
('meridian','Meridian Inclination Explorer','sun','electric',680,180,'hall-effect',2100,.25,8000,0,0,'Out-of-ecliptic thrust demonstration'),
('asteria','Asteria Asteroid-Belt Survey','sun','electric',560,160,'gridded-ion',3000,.22,10000,0,0,'Heliocentric dust and small-body survey'),
('swift','Swift Solar-Wind Monitor','sun','electric',150,35,'hall-effect',1600,.07,2000,0,0,'Distributed solar-wind monitoring'),
('agent-peregrine','Peregrine Polar Sail','sun','sail',72,3,'solar-sail',0,0,500,0,0,'Agent concept: inclined heliosphere mapping with a large low-mass sail'),
('agent-lantern','Lantern Quiet-Sky Observatory','sun','electric',320,95,'gridded-ion',3500,.12,6200,0,0,'Agent concept: move outward to survey zodiacal foreground'),
('agent-twinfin','Twinfin Jovian Radio Scout','jupiter','flyby',210,55,'monopropellant',235,30,0,260,4,'Agent concept: compact dual-boom radio interferometer'),
('agent-courier','Courier Propulsion Laboratory','sun','electric',950,350,'hall-effect',2200,.4,16000,0,0,'Agent concept: compare high-duty electric thrust schedules'),
('agent-mirrorglass','Mirrorglass Venus Spectrometer','venus','flyby',240,95,'bipropellant',325,650,2000,0,1.2,'Agent concept: low-mass Venus atmospheric spectroscopy')]
fleet=[]
for n,row in enumerate(rows):
 ident,name,target,mode,dry,fuel,prop,isp,thrust,solar,rtg,years,mission=row
 size=max(.5,(dry/220)**(1/3));bus=[round(size,3),round(size*1.2,3),round(size*.85,3)];payload=min(dry*.18,180)
 craft={'id':ident,'name':name,'cohort':'agent-designed' if n>=25 else 'assigned-25','design_origin':'Codex-authored initial agent design; VM agent revisions pending' if n>=25 else 'Supplied concept specification / agent planning task','mission':mission,'target':target,'mission_mode':mode,'dry_mass_kg':dry,'propellant_mass_kg':fuel,'wet_mass_kg':dry+fuel,'payload_mass_kg':round(payload,1),'payload_description':mission,'bus_dimensions_m':bus,'propulsion':{'type':prop,'specific_impulse_s':isp,'max_thrust_N':thrust,'efficiency':.58,'propellant':'xenon' if prop in ['hall-effect','gridded-ion'] else 'concept chemical propellant' if isp>100 else 'nitrogen' if isp else 'none'},'power':{'solar_W_at_1AU':solar,'radioisotope_W':rtg,'hotel_W':min(180,max(35,(solar+rtg)*.1)),'solar_area_m2':round(solar/260,2),'battery_Wh':round((dry+fuel)*.3)},'communications':{'high_gain_dish_m':round(max(.3,min(3.7,size*1.1)),2),'band':'X/Ka concept','transmitter_W':min(80,max(10,dry*.04))},'thermal':{'radiator_area_m2':round(size**2*.7,2),'sunshield':target in ['mercury','venus']},'model':{'solar_span_m':round(2*math.sqrt(max(solar/260,0)/2)+bus[0],2),'sail_side_m':45 if n==21 else 65 if n==25 else 0,'boom_length_m':round(size*(5 if n in [0,3,27] else 2),2),'scale_units':'metres','qualification':'Concept geometry, not flight-qualified CAD'},'planning':{'preferred_transfer_years':years,'window_start_tdb':'2026-11-03T00:00:00','window_end_tdb':'2041-11-03T00:00:00','initial_condition':'Injected heliocentric state 0.01 AU sunward of Earth; launch ascent and booster not simulated','max_injection_C3_km2_s2':800,'encounter_radii':12 if target=='jupiter' else 15 if target=='mars' else 8,'thrust_days':500 if n in [20,23,28] else 250,'steering':'normal' if n in [22,25] else 'retrograde' if n in [19,24] else 'prograde','autonomous_iteration_limit':3},'specification_status':'Design assumptions to be checked by the planning agent'}
 fleet.append(craft)
assert len(fleet)==30 and sum(c['cohort']=='assigned-25' for c in fleet)==25
(R/'data/fleet-specifications.json').write_text(json.dumps(fleet,indent=2));print('Seeded 25 assigned vehicles and 5 original agent concepts')
if __name__=='__main__':pass
