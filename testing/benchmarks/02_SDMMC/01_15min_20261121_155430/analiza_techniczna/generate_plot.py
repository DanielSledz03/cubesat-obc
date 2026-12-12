#!/usr/bin/env python3
"""Publication-style 15 min SDMMC benchmark plot from source samples.csv.
Uses only actual rows; does not resample or smooth data.
"""
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.ticker import MultipleLocator, FuncFormatter

ROOT=Path(__file__).resolve().parent
DATA=ROOT/'samples.csv'
OUT=ROOT/'SDMMC_15min_wydajnosc_i_opoznienia'
df=pd.read_csv(DATA)
assert {'elapsed_s','phase','throughput_MiB_s','max_op_ms','errors','verify_errors'}.issubset(df.columns)
assert (df['errors']==0).all() and (df['verify_errors']==0).all()

plt.rcParams.update({
    'font.family': 'DejaVu Sans',
    'font.size': 10,
    'axes.titlesize': 12,
    'axes.labelsize': 10,
    'xtick.labelsize': 9,
    'ytick.labelsize': 9,
    'axes.edgecolor': '#58616b',
    'axes.linewidth': .65,
    'axes.spines.top': False,
    'axes.spines.right': False,
    'svg.fonttype': 'none',
    'savefig.facecolor': 'white',
})
phases=[
    (1,'Zapis\nsekwencyjny','#205a88'),
    (2,'Odczyt i\nweryfikacja','#23836c'),
    (3,'Małe pliki','#bb8533'),
    (4,'Operacje\nmieszane','#8065a5'),
    (5,'Weryfikacja\nkońcowa','#4f6d7d'),
]
fig,(ax,al)=plt.subplots(2,1,figsize=(13.5,7.4),sharex=True,
                           gridspec_kw={'height_ratios':[3.65,1.45],'hspace':.15})
fig.subplots_adjust(left=.089,right=.984,top=.875,bottom=.145)
fig.suptitle('Wydajność pamięci microSD w 15-minutowym teście SDMMC',
             x=.089,ha='left',y=.965,fontsize=15.5,fontweight='bold',color='#20272e')
fig.text(.089,.920,'Przepustowość aplikacyjna FatFs i maksymalne opóźnienia operacji',
         fontsize=10,color='#5a6471',ha='left')
for i,name,col in phases:
    a,b=(i-1)*3,i*3
    bg='#f5f7f9' if i%2==1 else '#ffffff'
    for aa in (ax,al):
        aa.axvspan(a,b,color=bg,lw=0,zorder=0)
        if a: aa.axvline(a,color='#b6bec5',lw=.8,linestyle=(0,(3,4)),zorder=1)
    sub=df.loc[df['phase']==i]
    ax.plot(sub['elapsed_s']/60,sub['throughput_MiB_s'],color=col,
            lw=1.35,solid_capstyle='round',zorder=3)
    ax.text((a+b)/2,1.085,name,color='#3c4752',weight='semibold',fontsize=9.1,
            ha='center',va='center',linespacing=1.22)
ax.set_xlim(0,15)
ax.set_ylim(-.012,1.17)
ax.set_yticks(np.arange(0,1.01,.2))
ax.yaxis.set_major_formatter(FuncFormatter(lambda x,p: f'{x:.1f}'.replace('.',',')))
ax.set_ylabel('Przepustowość [MiB/s]',labelpad=9)
ax.grid(axis='y',lw=.65,color='#d2d9df',alpha=.75,zorder=0)
ax.set_axisbelow(True)
ax.tick_params(axis='x',which='both',bottom=False,labelbottom=False)
ax.spines['bottom'].set_visible(False)

al.plot(df['elapsed_s']/60,df['max_op_ms'],lw=1.0,color='#626b75',alpha=.89,
        zorder=2,solid_capstyle='round')
maxrow=df.loc[df['max_op_ms'].idxmax()]
x,y=float(maxrow['elapsed_s'])/60,float(maxrow['max_op_ms'])
al.scatter([x],[y],s=34,color='#a13d35',zorder=4)
al.annotate('83 ms',xy=(x,y),xytext=(x+.38,y+10),fontsize=9,
            color='#8b312b',weight='bold',
            arrowprops={'arrowstyle':'-','color':'#a13d35','lw':.8},
            ha='left',va='center')
al.set_ylim(0,103)
al.set_yticks([0,20,40,60,80,100])
al.set_ylabel('Maks. opóźnienie [ms]',labelpad=9)
al.set_xlabel('Czas trwania eksperymentu [min]',labelpad=7)
al.xaxis.set_major_locator(MultipleLocator(1))
al.grid(axis='y',lw=.65,color='#d2d9df',alpha=.75)
al.set_axisbelow(True)
fig.text(.089,.056,'Źródło: 897 zarejestrowanych próbek; dane rzeczywiste, bez wygładzania. '
         'Opóźnienie = maksimum w oknie pomiarowym (~1 s).',
         ha='left',fontsize=8.7,color='#626b75')
for suffix in ('.png','.svg','.pdf'):
    fig.savefig(str(OUT)+suffix,dpi=300)
plt.close(fig)
print('Saved:',OUT)
