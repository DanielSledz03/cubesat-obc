from __future__ import annotations
from pathlib import Path
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.ticker import MultipleLocator, FuncFormatter
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import argparse

ROOT=Path(__file__).resolve().parent
parser=argparse.ArgumentParser(description='Wykresy eksperymentu CAN SilesiaSat1 z oryginalnego CSV')
parser.add_argument('--csv',type=Path,default=ROOT/'samples_zrodlo.csv')
parser.add_argument('--plan',type=Path,default=ROOT/'plan_zrodlo.json')
parser.add_argument('--outdir',type=Path,default=ROOT)
args=parser.parse_args()
OUT=args.outdir
OUT.mkdir(parents=True,exist_ok=True)
df=pd.read_csv(args.csv)
df['minutes']=df.t_s/60
PH=4294967295

# Journal-style technical figures, no floating callouts or overlapped headings.
INK='#24313c'; MUTED='#5e6c76'; BLUE='#225f86'; RUST='#9c653d'; GRID='#dce2e6'; SHADOW='#f2f4f5'; GREEN='#277367'
plt.rcParams.update({
 'font.family':'DejaVu Sans','font.size':10.0,'figure.facecolor':'white',
 'axes.facecolor':'white','text.color':INK,'axes.labelcolor':INK,
 'xtick.color':MUTED,'ytick.color':MUTED,'axes.edgecolor':'#9aa7b0',
 'savefig.facecolor':'white','svg.fonttype':'path',
 'lines.solid_capstyle':'round'
})

def academic_axes(ax):
    ax.spines['top'].set_visible(False)
    ax.spines['right'].set_visible(False)
    for s in ('left','bottom'):
        ax.spines[s].set_linewidth(.7)
        ax.spines[s].set_color('#a7b0b7')
    ax.tick_params(axis='both',length=0,pad=6,labelsize=9)
    ax.set_axisbelow(True)
    ax.grid(axis='y',color=GRID,linewidth=.8)

def header(fig, title, subtitle):
    fig.text(.085,.963,title,ha='left',va='top',fontsize=16.5,fontweight='semibold',color=INK)
    fig.text(.085,.923,subtitle,ha='left',va='top',fontsize=9.5,color=MUTED)
    fig.add_artist(Line2D([.085,.965],[.900,.900],transform=fig.transFigure,lw=.75,color=GRID))

def save(fig,stem):
    fig.savefig(OUT/(stem+'.png'),dpi=300,facecolor='white')
    fig.savefig(OUT/(stem+'.svg'),facecolor='white')
    plt.close(fig)

# Figure 1: total campaign
fig=plt.figure(figsize=(12.9,8.4))
header(fig,'Przebieg obciążenia magistrali CAN','SilesiaSat1 OBC   /   1 Mbit/s   /   15 min   /   21 faz testowych')
# Deliberately reserve a substantial gap between top legend and heading; and bottom caption.
gs=fig.add_gridspec(2,1,left=.085,right=.965,top=.840,bottom=.146,hspace=.24,height_ratios=[3.1,1.05])
ax=fig.add_subplot(gs[0]); ax2=fig.add_subplot(gs[1],sharex=ax)

# Phase boundaries from planned 900-s schedule (not the sampling timestamps)
import json
phases=json.loads(args.plan.read_text(encoding='utf-8'))['phases']
cur=0; max_spans=[]
for phase in phases:
    if phase['rate']==PH:
        max_spans.append((cur/60,(cur+phase['seconds'])/60,phase['id']))
    cur+=phase['seconds']

for a,b,_ in max_spans:
    for dest in (ax,ax2):
        dest.axvspan(a,b,facecolor=SHADOW,edgecolor='none',zorder=0)

# target trace: one constant horizontal segment per non-MAX phase and vertical transition at changed non-MAX sections
cur=0
for phase in phases:
    if phase['rate']!=PH:
        ax.hlines(phase['rate'],cur/60,(cur+phase['seconds'])/60,colors=RUST,linestyles=(0,(5,3)),linewidth=1.35,zorder=3)
    cur+=phase['seconds']
# Connecting vertical edges only for consecutive capped-rate sections, if both non-MAX
cur=0
for a,b in zip(phases,phases[1:]):
    cur += a['seconds']
    if a['rate']!=PH and b['rate']!=PH and a['rate']!=b['rate']:
        ax.vlines(cur/60,min(a['rate'],b['rate']),max(a['rate'],b['rate']),color=RUST,linewidth=1.25,linestyles=(0,(5,3)),zorder=3)

ax.plot(df.minutes,df.fps,lw=1.45,color=BLUE,zorder=5)
ax.set_ylabel('Liczba ramek na sekundę [1/s]',fontsize=10.2,labelpad=12)
ax.set_ylim(-200,9250);ax.set_xlim(0,15.05)
ax.yaxis.set_major_locator(MultipleLocator(2000))
academic_axes(ax)
plt.setp(ax.get_xticklabels(),visible=False)

handles=[Line2D([0],[0],color=BLUE,lw=1.6,label='Odebrane ramki'),
         Line2D([0],[0],color=RUST,lw=1.5,ls=(0,(5,3)),label='Obciążenie zadane'),
         Patch(facecolor=SHADOW,edgecolor='#cfd7dc',label='Fazy MAX')]
ax.legend(handles=handles,loc='upper left',bbox_to_anchor=(.005,.995),ncol=3,frameon=False,fontsize=9.1,handlelength=2.8,columnspacing=2.8,borderaxespad=.2)

valid=df[df.hb_gap_ms>0]
ax2.plot(valid.minutes,valid.hb_gap_ms,lw=1.12,color=GREEN,zorder=4)
ax2.axhline(1000,lw=.85,color='#9aa5ad',ls=(0,(3,3)),zorder=3)
ax2.set_ylabel('Odstęp HEARTBEAT [ms]',fontsize=10.2,labelpad=12)
ax2.set_ylim(997.8,1002.2)
ax2.set_yticks([998,1000,1002])
ax2.xaxis.set_major_locator(MultipleLocator(1))
ax2.set_xlabel('Czas od rozpoczęcia testu [min]',fontsize=10.2,labelpad=11)
academic_axes(ax2)

fig.text(.085,.071,'Źródło: pomiary stanowiska OBC (STM32L452, TCAN3413) – ESP32 (SN65HVD230).',color=MUTED,fontsize=8.7)
fig.text(.085,.049,'Fazy MAX nie mają zadanej liczby ramek/s; odstęp HEARTBEAT nie jest opóźnieniem transmisji CAN.',color=MUTED,fontsize=8.7)
save(fig,'01_przebieg_15_min')

# Figure 2: MAX & pulsed operation
fig=plt.figure(figsize=(12.9,8.7))
header(fig,'Stabilność transmisji przy dużym obciążeniu','SilesiaSat1 OBC   /   1 Mbit/s   /   rejestracja z rozdzielczością ok. 1 s')
gs=fig.add_gridspec(2,1,left=.085,right=.965,top=.845,bottom=.142,hspace=.48,height_ratios=[1.0,1.32])
ax=fig.add_subplot(gs[0]); axp=fig.add_subplot(gs[1])

max_df=df[df.planned_phase==6].copy()
x=max_df.t_s-max_df.t_s.iloc[0]
stable=max_df.fps.iloc[2:]
mean=stable.mean()
ax.axvspan(0,2,facecolor=SHADOW,zorder=0)
ax.plot(x,max_df.fps,color=BLUE,lw=1.45,label='Odebrane ramki')
ax.axhline(mean,lw=1.35,color=RUST,ls=(0,(5,3)),label=f'Średnia po stabilizacji: {mean:,.1f} 1/s'.replace(',',' '))
ax.set_xlim(0,119)
ax.set_ylim(7950,8650)
ax.yaxis.set_major_locator(MultipleLocator(200))
ax.xaxis.set_major_locator(MultipleLocator(20))
ax.set_ylabel('Ramki/s [1/s]',labelpad=12)
ax.set_xlabel('Czas w fazie MAX [s]',labelpad=10)
academic_axes(ax)
ax.set_title('A. Transmisja ciągła MAX przez 120 s',loc='left',fontsize=11.2,fontweight='medium',pad=14)
ax.legend(loc='lower right',bbox_to_anchor=(.995,.04),ncol=2,frameon=False,fontsize=9,handlelength=2.8,borderaxespad=.2)

pulse=df[(df.planned_phase>=8)&(df.planned_phase<=19)].copy()
pulse['x']=pulse.t_s-630.0
for phase in [8,10,12,14,16,18]:
    g=pulse[pulse.planned_phase==phase]
    # The planned pulses are ten seconds each; first pulses align with 630,650,...
    start=int(sum(p['seconds'] for p in phases[:phase-1])-630)
    axp.axvspan(start,start+10,facecolor=SHADOW,zorder=0)

axp.plot(pulse.x,pulse.fps,color=BLUE,lw=1.6,zorder=4)
axp.set_xlim(0,125)
axp.set_ylim(-350,9150)
axp.yaxis.set_major_locator(MultipleLocator(2000))
axp.xaxis.set_major_locator(MultipleLocator(10))
axp.set_ylabel('Ramki/s [1/s]',labelpad=12)
axp.set_xlabel('Czas od rozpoczęcia cykli [s]',labelpad=10)
academic_axes(axp)
axp.set_title('B. Sześć impulsów MAX / STOP (10 s / 10 s)',loc='left',fontsize=11.2,fontweight='medium',pad=14)
axp.legend(handles=[Patch(facecolor=SHADOW,edgecolor='#d0d6da',label='Zadany okres MAX'),Line2D([0],[0],color=BLUE,lw=1.6,label='Odebrane ramki')],
           loc='upper left',bbox_to_anchor=(.005,.99),ncol=2,frameon=False,fontsize=9.0,handlelength=2.8,columnspacing=2.5,borderaxespad=.2)

fig.text(.085,.066,'Wyniki fazy MAX: średnia 8 392,6 ramek/s (po pominięciu dwóch pierwszych próbek); maksimum 8 495 ramek/s.',fontsize=8.65,color=MUTED)
fig.text(.085,.044,'Próbki na granicach faz mogą obejmować część poprzedniego interwału pomiarowego.',fontsize=8.65,color=MUTED)
save(fig,'02_MAX_i_impulsy')

