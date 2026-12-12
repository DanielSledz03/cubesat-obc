#!/usr/bin/env python3
"""Powtarzalna analiza 15-minutowych testów CAN SilesiaSat1 (CSV; Matplotlib)."""
import csv
import io
import json
import statistics
import zipfile
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter, MultipleLocator
from matplotlib.patches import Patch

HERE = Path(__file__).resolve().parent
if (HERE / 'dane_zrodlowe' / '20261121_135725.zip').exists():
    ROOT = HERE / 'dane_zrodlowe'
    OUT = HERE
else:
    ROOT = HERE
    OUT = HERE / 'SilesiaSat_CAN_500kb_1Mb_20261121'
OUT.mkdir(exist_ok=True)

SOURCES = {
    '500': ROOT / '20261121_135725.zip',
    '1000': ROOT / '20261121_132122.zip',
}
COLOR_500 = '#156b83'   # ink teal
COLOR_1000 = '#bc6b32' # muted copper
INK = '#253746'
SLATE = '#6b7a86'
GRID = '#e0e6e9'


def from_zip(f, ending):
    with zipfile.ZipFile(f) as z:
        name = next(s for s in z.namelist() if s.endswith(ending) and not s.startswith('__MACOSX/'))
        return z.read(name)


def read_data(path):
    raw_csv=from_zip(path, '/samples.csv')
    raw_plan=from_zip(path, '/plan.json')
    raw_summary=from_zip(path, '/podsumowanie.json')
    raw_events=from_zip(path, '/events.txt')
    return {
        'rows': list(csv.DictReader(io.StringIO(raw_csv.decode('utf-8-sig')))),
        'plan': json.loads(raw_plan),
        'summary': json.loads(raw_summary),
        'events': raw_events.decode('utf-8-sig').splitlines(),
        'raw': {'samples.csv':raw_csv,'plan.json':raw_plan,'podsumowanie.json':raw_summary,'events.txt':raw_events}
    }

D = {key:read_data(path) for key,path in SOURCES.items()}
for key,d in D.items():
    src=OUT/'dane_zrodlowe'/('500_kbit' if key=='500' else '1000_kbit')
    src.mkdir(parents=True,exist_ok=True)
    for name,b in d['raw'].items(): (src/name).write_bytes(b)


# Zapis statystyk na podstawie wybranych próbek ustabilizowanych.
def phase_rates(d, phase, exclude_first=2):
    data=[float(r['fps']) for r in d['rows'] if int(r['planned_phase'])==phase]
    if len(data)<=exclude_first: raise RuntimeError(f'Brak wystarczających próbek: {phase}')
    return data[exclude_first:]


def fmt_num(n,decimals=0):
    return f'{n:,.{decimals}f}'.replace(',',' ').replace('.',',')


def config_ax(ax):
    ax.set_facecolor('white')
    for side in ('top','right'): ax.spines[side].set_visible(False)
    for side in ('bottom','left'): ax.spines[side].set_color('#a6b1b8')
    ax.tick_params(axis='both',colors=INK,length=3,pad=7,labelsize=9)
    ax.grid(True,axis='y',color=GRID,lw=.85)
    ax.set_axisbelow(True)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v,_:fmt_num(v)))

plt.rcParams.update({
    'font.family':'DejaVu Sans',
    'font.size':10,
    'axes.titlesize':13,
    'savefig.facecolor':'white',
    'figure.facecolor':'white',
    'svg.fonttype':'none',
    'lines.solid_capstyle':'round',
    'lines.dash_capstyle':'round'
})

# Fazy z planu są nominalnie 900 s, w próbkach 903 s z uwagi na zegar i start.
phase_def=D['500']['plan']['phases']
segments=[]
pos=0
for p in phase_def:
    start=pos; end=start+p['seconds']
    segments.append((p['id'],start,end,p['rate']))
    pos=end
assert pos==900

# Rysunek 1: 500 kbit/s, pełny przebieg, rzeczywiste wyniki i zadanie.
fig=plt.figure(figsize=(13.6,6.9),dpi=150)
fig.text(.075,.955,'Test obciążeniowy magistrali CAN — 500 kbit/s',fontsize=17,color=INK,weight='bold',va='top')
fig.text(.075,.906,'Przebieg 15-minutowego eksperymentu  •  klasyczny CAN, ramki 11-bitowe, 8 bajtów danych',fontsize=9.5,color=SLATE,va='top')
ax=fig.add_axes([.075,.280,.895,.55])
config_ax(ax)
ax.set_ylim(-230,9000); ax.set_xlim(0,15.08)
ax.yaxis.set_major_locator(MultipleLocator(2000))
ax.xaxis.set_major_locator(MultipleLocator(1))
ax.xaxis.set_minor_locator(MultipleLocator(.5))
ax.set_xlabel('Czas od rozpoczęcia eksperymentu [min]',fontsize=10,color=INK,labelpad=12)
ax.set_ylabel('Liczba ramek na sekundę [ramek/s]',fontsize=10,color=INK,labelpad=14)
# Delikatne podświetlenie faz MAX, bez zbędnych etykiet nad danymi.
for idx,start,end,rate in segments:
    if rate==4294967295:
        ax.axvspan(start/60,end/60,facecolor='#dcecf0',alpha=.55,zorder=0,linewidth=0)
for idx,start,end,rate in segments:
    if rate!=4294967295:
        ax.hlines(rate,start/60,end/60,color='#9a9fa6',lw=1.55,linestyle=(0,(4,3)),alpha=.92,zorder=2)
rows=D['500']['rows']
x=np.array([float(r['t_s'])/60 for r in rows]); y=np.array([float(r['fps']) for r in rows]);
ax.plot(x,y,color=COLOR_500,lw=1.72,zorder=3)
ax.text(8.50,8700,'MAX — 120 s',color=SLATE,fontsize=9,ha='center',va='top')
ax.text(11.51,8700,'6 impulsów MAX/STOP',color=SLATE,fontsize=9,ha='center',va='top')
# Legend in reserved whitespace below axes
from matplotlib.lines import Line2D
handles=[Line2D([0],[0],color=COLOR_500,lw=2.1,label='Odebrana liczba ramek'),
         Line2D([0],[0],color='#9a9fa6',lw=1.7,linestyle=(0,(4,3)),label='Obciążenie zadane (bez faz MAX)'),
         Patch(facecolor='#dcecf0',edgecolor='none',label='Faza MAX')]
fig.legend(handles=handles,loc='lower left',bbox_to_anchor=(.071,.128),ncol=3,frameon=False,fontsize=9.2,handlelength=2.6,columnspacing=2.5)
fig.text(.075,.058,'Wartości dla faz MAX oznaczają brak ograniczenia generatora. Dane źródłowe: ESP32, próbki co około 1 s.',fontsize=8.7,color=SLATE)
fig.text(.075,.033,'Źródło: pomiar własny, 21.11.2026. Brak wygładzania i interpolacji.',fontsize=8.4,color=SLATE)
for ext in ('png','svg'):
    fig.savefig(OUT/f'01_CAN_500k_przebieg_15min.{ext}',dpi=300 if ext=='png' else None)
plt.close(fig)

# Rysunek 2: porównanie mean FPS dla faz po ustabilizowaniu.
phases=[(2,'500'),(3,'2 000'),(4,'5 000'),(5,'8 000'),(6,'MAX'),(20,'3 000*')]
m500=[statistics.mean(phase_rates(D['500'],pid)) for pid,_ in phases]
m1000=[statistics.mean(phase_rates(D['1000'],pid)) for pid,_ in phases]
fig=plt.figure(figsize=(12.8,6.5),dpi=150)
fig.text(.083,.949,'Porównanie wydajności CAN przy 500 kbit/s i 1 Mbit/s',fontsize=16.5,color=INK,weight='bold',va='top')
fig.text(.083,.896,'Średnia liczba odebranych ramek/s w ustabilizowanych częściach poszczególnych faz',fontsize=9.6,color=SLATE,va='top')
ax=fig.add_axes([.085,.275,.885,.53]); config_ax(ax)
centers=np.arange(len(phases),dtype=float); width=.34
b1=ax.bar(centers-width/2,m500,width,color=COLOR_500,edgecolor='none',label='500 kbit/s',zorder=3)
b2=ax.bar(centers+width/2,m1000,width,color=COLOR_1000,edgecolor='none',label='1 Mbit/s',zorder=3)
ax.set_ylim(0,9600); ax.yaxis.set_major_locator(MultipleLocator(2000))
ax.set_ylabel('Średnia przepustowość [ramek/s]',fontsize=10,color=INK,labelpad=13)
ax.set_xlabel('Obciążenie zadane [ramek/s]',fontsize=10,color=INK,labelpad=12)
ax.set_xticks(centers,[label for _,label in phases],fontsize=9.3)
for bars in (b1,b2):
    for rect in bars:
        value=rect.get_height()
        ax.text(rect.get_x()+rect.get_width()/2,value+90,fmt_num(value),ha='center',va='bottom',fontsize=8.2,color=INK)
fig.legend(loc='lower left',bbox_to_anchor=(.077,.122),ncol=2,frameon=False,fontsize=9.5,handles=[Patch(facecolor=COLOR_500,label='500 kbit/s'),Patch(facecolor=COLOR_1000,label='1 Mbit/s')],columnspacing=2.7)
fig.text(.083,.070,'MAX — brak ograniczenia generatora; *3000 ramek/s po cyklach MAX/STOP.',fontsize=8.7,color=SLATE)
fig.text(.083,.041,'Pominięto po 2 pierwsze próbki każdej fazy, aby ograniczyć wpływ przełączania obciążenia.',fontsize=8.7,color=SLATE)
for ext in ('png','svg'): fig.savefig(OUT/f'02_CAN_500k_vs_1M_porownanie.{ext}',dpi=300 if ext=='png' else None)
plt.close(fig)

# Rysunek 3: czasowa stabilność maksymalnej transmisji 120 s
fig=plt.figure(figsize=(12.8,6.1),dpi=150)
fig.text(.083,.95,'Stabilność transmisji przy maksymalnym obciążeniu',fontsize=17,color=INK,weight='bold',va='top')
fig.text(.083,.892,'Porównanie 120-sekundowych faz MAX w dwóch niezależnych eksperymentach',fontsize=9.6,color=SLATE,va='top')
ax=fig.add_axes([.087,.29,.88,.50]); config_ax(ax)
ax.set_xlim(0,120); ax.set_ylim(0,9250)
ax.yaxis.set_major_locator(MultipleLocator(2000)); ax.xaxis.set_major_locator(MultipleLocator(20))
ax.set_ylabel('Odebrane ramki [ramek/s]',fontsize=10,color=INK,labelpad=13)
ax.set_xlabel('Czas w fazie MAX [s]',fontsize=10,color=INK,labelpad=12)
for key,color,label in [('500',COLOR_500,'500 kbit/s'),('1000',COLOR_1000,'1 Mbit/s')]:
    rows=[r for r in D[key]['rows'] if int(r['planned_phase'])==6]
    x0=float(rows[0]['t_s'])
    xx=[float(r['t_s'])-x0 for r in rows]
    yy=[float(r['fps']) for r in rows]
    mean=statistics.mean(yy[2:])
    ax.plot(xx,yy,color=color,lw=1.55,label=f'{label} — średnia {fmt_num(mean,1)} ramek/s')
fig.legend(loc='lower left',bbox_to_anchor=(.079,.12),frameon=False,ncol=2,fontsize=9.1,columnspacing=2.8,handlelength=3.2)
fig.text(.083,.058,'Obie krzywe przedstawiają surowe próbki 1 s; pomiary wykonano osobno, przy tym samym harmonogramie.',fontsize=8.7,color=SLATE)
for ext in ('png','svg'): fig.savefig(OUT/f'03_CAN_MAX_stabilnosc.{ext}',dpi=300 if ext=='png' else None)
plt.close(fig)

# Raport tekstowy do interpretacji źródeł i powtarzalność
p5=D['500']['summary']; p1=D['1000']['summary']
readme=f'''# SilesiaSat1 — porównanie CAN 500 kbit/s i 1 Mbit/s

Wszystkie wykresy wykonano **programowo w Pythonie (NumPy + Matplotlib)**, bez generatywnego AI do rysowania.

## Dane

- 500 kbit/s: archiwum użytkownika `20261121_135725.zip`.
- 1 Mbit/s: archiwum użytkownika `20261121_132122.zip`.
- W obu archiwach zapisano po 903 próbki, pełne 21 faz.
- W folderach `dane_zrodlowe/` znajdują się niezmienione pliki źródłowe (CSV, JSON, log zdarzeń).

## Najważniejsze wyniki

| Parametr | 500 kbit/s | 1 Mbit/s |
| --- | ---: | ---: |
| Odebrane ramki testowe | {fmt_num(p5['last_total_frames'])} | {fmt_num(p1['last_total_frames'])} |
| Przesłane dane użytkowe, MB (10^6 B) | {fmt_num(p5['payload_MB_observed'],3)} | {fmt_num(p1['payload_MB_observed'],3)} |
| MAX 120 s, średnia po odrzuceniu pierwszych 2 próbek, ramek/s | {fmt_num(m500[4],1)} | {fmt_num(m1000[4],1)} |
| Maksymalny FPS z całego pomiaru | {fmt_num(max(float(r['fps']) for r in D['500']['rows']))} | {fmt_num(max(float(r['fps']) for r in D['1000']['rows']))} |
| Braki sekwencyjne | {p5['missing_delta']} | {p1['missing_delta']} |
| Nieprawidłowe dane | {p5['bad_delta']} | {p1['bad_delta']} |
| Odbiornik: utracone / przepełnione | {p5['rxmiss_delta']} / {p5['rx_overrun_delta']} | {p1['rxmiss_delta']} / {p1['rx_overrun_delta']} |
| Przyrost licznika błędów magistrali | {p5['bus_error_delta']} | {p1['bus_error_delta']} |
| Największa przerwa między HEARTBEAT, ms | {p5['max_observed_hb_gap_ms']} | {p1['max_observed_hb_gap_ms']} |

W zakresie 500–2000 ramek/s obie konfiguracje osiągają wartości zadane. Przy 500 kbit/s obciążenia 5000 i 8000 ramek/s są niewykonalne; uzyskane 4177–4178 ramek/s pokazują nasycenie magistrali. Przy 1 Mbit/s poziomy 5000 i 8000 ramek/s są osiągalne. Długotrwała faza MAX dała ok. {fmt_num(m1000[4]/m500[4],3)}× wyższą przepustowość przy 1 Mbit/s.

W pliku **plan.json dla testu 500 kbit/s** pole `bitrate` pozostało błędnie ustawione na `1000000`. Nie zmieniamy oryginalnego źródła. Oznaczenie pomiaru jako 500 kbit/s bazuje na informacji użytkownika o konfiguracji STM32 i ESP32 oraz na spójności wyników z granicą przepustowości CAN 500 kbit/s. Brak niezależnego pomiaru oscyloskopem lub analizatorem magistrali.

## Ograniczenia

- Dane odzwierciedlają skuteczny odbiór i diagnostykę ESP32, nie sprzętowy pomiar procentowego zajęcia magistrali.
- `hb_age_ms` nie jest jednostronnym opóźnieniem propagacji CAN; do regularności należy wykorzystywać `hb_gap_ms`.
- Zaobserwowany brak przyrostu liczników błędów nie dowodzi zerowego poziomu zakłóceń w warstwie fizycznej.
- Wykresy porównawcze wyłączają po 2 pierwsze próbki każdej fazy przy obliczaniu średnich (nie przy rysowaniu przebiegów); surowe dane nie są wygładzane.
- Pomiar jest pojedynczym przebiegiem przy każdym bitrate. Nie wyznaczamy przedziałów ufności z wielu niezależnych powtórzeń.

## Odtwarzanie

Uruchom `python make_figures.py` w folderze tej paczki (wymaga `matplotlib` i `numpy`). Dołączone oryginalne ZIP-y znajdują się w `dane_zrodlowe/`. Skrypt odtwarza wszystkie wykresy.
'''
(OUT/'ANALIZA_i_UWAGI.md').write_text(readme,encoding='utf-8')
(OUT/'make_figures.py').write_text(Path(__file__).read_text(encoding='utf-8'),encoding='utf-8')
print('ANALYSIS',fmt_num(m500[4],2),fmt_num(m1000[4],2),fmt_num(m1000[4]/m500[4],3))
for f in sorted(OUT.glob('*.png')): print('FIG',f, f.stat().st_size)
