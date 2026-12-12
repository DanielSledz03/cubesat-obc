from __future__ import annotations
import argparse, json, zipfile
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.ticker import MultipleLocator

C_BLUE='#1566a7'; C_ORANGE='#d86d26'; C_DARK='#12243d'; C_TEAL='#16948a'; C_BG='#f5f8fc'; C_BORDER='#c9d5e0'
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10.5,'axes.labelcolor':C_DARK,'text.color':C_DARK,'axes.edgecolor':C_BORDER,'xtick.color':'#4b647e','ytick.color':'#4b647e','axes.titlesize':12,'axes.titleweight':'bold','figure.facecolor':'white','axes.facecolor':'white','grid.alpha':0.28,'svg.fonttype':'none','savefig.facecolor':'white'})

def clean(ax):
    ax.spines[['top','right']].set_visible(False)
    ax.grid(True, axis='y', color='#b8c6d5', linewidth=.65)
    ax.tick_params(axis='both', which='both', length=0, pad=7)

def build(csv:Path, out:Path):
    out.mkdir(parents=True,exist_ok=True)
    df=pd.read_csv(csv)
    df['min']=df['t_s']/60
    groups=df.groupby('planned_phase',sort=True)
    phases = {}
    for ph,g in groups:
        phases[int(ph)]={'name':g.phase_name.iloc[0], 'rate':int(g.target_fps.iloc[0]), 'n':len(g),'start':float(g['min'].iloc[0]),'end':float(g['min'].iloc[-1]), 'mean':float(g.fps.mean()),'mean_stable':float(g.fps.iloc[2:].mean()) if len(g)>2 else np.nan, 'max':float(g.fps.max())}
    MAX=int(2**32-1)
    # Figure 1: overview
    fig, (ax, axhb)=plt.subplots(2,1,figsize=(14.4,8.1),sharex=True,gridspec_kw={'height_ratios':[3.5,1.25],'hspace':.15})
    fig.subplots_adjust(top=.835,bottom=.12,left=.078,right=.98)
    fig.suptitle('SilesiaSat1 OBC  |  Badanie wydajności CAN 1 Mbit/s',x=.078,ha='left',y=.968,fontsize=19,fontweight='bold',color=C_DARK)
    fig.text(.078,.927,'21 faz  •  900 s harmonogramu  •  3 556 895 odebranych ramek testowych  •  0 wykrytych anomalii', fontsize=10.6,color='#58708c')
    for ph,g in groups:
        if int(g.target_fps.iloc[0]) == MAX:
            st = 0 if ph==1 else sum([60,60,90,120,120,120,60,10,10,10,10,10,10,10,10,10,10,10,10,90,60][:int(ph)-1])/60
            dur = (120 if ph==6 else 10)/60
            ax.axvspan(st, st+dur,color='#d8e8f4',alpha=.75,zorder=0)
            axhb.axvspan(st, st+dur,color='#d8e8f4',alpha=.75,zorder=0)
    req=df['target_fps'].astype(float).mask(df.target_fps==MAX)
    # do not connect across gaps (MAX)
    ax.step(df['min'],req,where='post',color=C_ORANGE,linewidth=1.4,linestyle=(0,(5,3)),label='Zadane ramki/s (bez faz MAX)',zorder=4,alpha=.92)
    ax.plot(df['min'],df['fps'],color=C_BLUE,linewidth=1.45,label='Odebrane ramki/s',zorder=3)
    ax.set_ylabel('Ramki na sekundę [1/s]',labelpad=13)
    ax.set_ylim(-400,9500); ax.set_xlim(0,15.07)
    clean(ax); ax.xaxis.set_major_locator(MultipleLocator(1));ax.yaxis.set_major_locator(MultipleLocator(2000))
    ax.legend(loc='upper left',ncol=2,frameon=True,facecolor='white',edgecolor=C_BORDER,fontsize=9.6)
    ax.text(8.5,9150,'MAX 120 s',ha='center',fontsize=9.7,fontweight='bold',color=C_BLUE)
    ax.text(11.5,9150,'6 impulsów MAX / STOP',ha='center',fontsize=9.7,fontweight='bold',color=C_BLUE)
    mask=df['hb_gap_ms']>0
    axhb.plot(df.loc[mask,'min'],df.loc[mask,'hb_gap_ms'], color=C_TEAL,lw=1.2)
    axhb.axhline(1000,color='#95a6b8',lw=.8,ls=(0,(3,3)))
    axhb.set_ylim(993,1007)
    axhb.set_yticks([995,1000,1005])
    axhb.set_ylabel('Odstęp HEARTBEAT [ms]',labelpad=13)
    clean(axhb);axhb.xaxis.set_major_locator(MultipleLocator(1))
    axhb.set_xlabel('Czas od rozpoczęcia eksperymentu [min]',labelpad=10)
    axhb.text(.99,.90, 'maks. odstęp: 1001 ms',transform=axhb.transAxes,ha='right',va='top',fontsize=9.8,color=C_TEAL,bbox={'facecolor':'white','edgecolor':'none','alpha':.94,'pad':3})
    fig.text(.078,.045,'Źródło: pomiary stanowiska STM32L452 + TCAN3413 ↔ ESP32 + SN65HVD230. Fazy MAX oznaczono niebieskim tłem.',fontsize=8.9,color='#61768c')
    for fmt in ['png','svg']:
        fig.savefig(out/f'CAN_15min_przebieg.{fmt}',dpi=300)
    plt.close(fig)
    # Figure 2: saturation stability and pulses
    fig,(axmax,axp)=plt.subplots(2,1,figsize=(13.2,8),gridspec_kw={'height_ratios':[1,1.25],'hspace':.34})
    fig.subplots_adjust(top=.81,bottom=.11,left=.095,right=.965)
    fig.suptitle('SilesiaSat1 OBC  |  Stabilność transmisji pod obciążeniem',x=.095,ha='left',y=.965,fontsize=18.5,fontweight='bold',color=C_DARK)
    fig.text(.095,.921,'Test ciągły MAX (120 s) oraz sześć zmian MAX / STOP przy 1 Mbit/s', fontsize=10.4,color='#58708c')
    maxdata=df[df.planned_phase==6].copy()
    x=maxdata.t_s-maxdata.t_s.iloc[0]
    ss=maxdata.fps.iloc[2:]
    mean=ss.mean()
    axmax.plot(x,maxdata.fps,color=C_BLUE,lw=1.5)
    axmax.axhline(mean,color=C_ORANGE,linestyle='--',lw=1.6,label=f'Średnia po stabilizacji: {mean:,.1f} ramek/s'.replace(',',' '))
    axmax.axvspan(0,1.9,color='#fff0e4',alpha=.8)
    axmax.set_xlim(0,119);axmax.set_ylim(7900,8650)
    axmax.set_title('A  |  Długotrwałe nasycenie magistrali',loc='left',pad=12)
    axmax.set_ylabel('Odebrane ramki/s')
    axmax.set_xlabel('Czas w fazie MAX [s]')
    axmax.legend(loc='lower right',frameon=True,facecolor='white',edgecolor=C_BORDER,fontsize=9.8)
    clean(axmax)
    # six pulse cycles at full timeline seconds
    pulse=df[(df.planned_phase>=8)&(df.planned_phase<=19)]
    axp.plot(pulse.t_s-630,pulse.fps,color=C_BLUE,lw=1.45)
    for ph in [8,10,12,14,16,18]:
        start=sum([60,60,90,120,120,120,60,10,10,10,10,10,10,10,10,10,10,10,10,90,60][:ph-1])-630
        axp.axvspan(start,start+10,color='#d8e8f4',alpha=.85)
    axp.set_xlim(0,125);axp.set_ylim(-350,9100)
    axp.yaxis.set_major_locator(MultipleLocator(2000))
    axp.xaxis.set_major_locator(MultipleLocator(10))
    axp.set_title('B  |  Sześć cykli obciążenie / regeneracja',loc='left',pad=12)
    axp.set_ylabel('Odebrane ramki/s')
    axp.set_xlabel('Czas od rozpoczęcia sekwencji impulsów [s]')
    axp.text(.98,.93,'Niebieskie tło: zadane MAX  •  białe tło: zadane 0',transform=axp.transAxes,ha='right',va='top',fontsize=9.2,color='#58708c',bbox={'facecolor':'white','edgecolor':'none','alpha':.94,'pad':3})
    clean(axp)
    fig.text(.095,.038,'Dane są liczone w oknach 1 s. Pierwsza próbka po zmianie fazy może obejmować transmisję z poprzedniego etapu.',fontsize=8.8,color='#61768c')
    for fmt in ['png','svg']:
        fig.savefig(out/f'CAN_MAX_i_impulsy.{fmt}',dpi=300)
    plt.close(fig)
    # summary report
    meta = {
        'data_start_utc': str(df.utc.iloc[0]),
        'data_end_utc':str(df.utc.iloc[-1]),
        'n_samples':int(len(df)),
        'frames_received':int(df.total.iloc[-1]),
        'payload_bytes':int(df.total.iloc[-1])*8,
        'max_fps':int(df.fps.max()),
        'sustained_max_mean_fps_excluding_2_transition_samples':float(mean),
        'sustained_max_std_fps_excluding_2_transition_samples':float(ss.std()),
        'hb_count':int(df.hb_count.iloc[-1]),
        'max_hb_gap_ms':int(df.hb_gap_ms.max()),
        'missing_delta':int(df.missing.iloc[-1]-df.missing.iloc[0]),
        'bad_delta':int(df.bad.iloc[-1]-df.bad.iloc[0]),
        'order_delta':int(df.order.iloc[-1]-df.order.iloc[0]),
        'overrun_delta':int(df.overrun.iloc[-1]-df.overrun.iloc[0]),
        'rxmiss_delta':int(df.rxmiss.iloc[-1]-df.rxmiss.iloc[0]),
        'bus_error_delta':int(df.buserr.iloc[-1]-df.buserr.iloc[0]),
        'all_phase_match':bool(df.phase_match.all()),
        'all_can_running':bool((df.can_state==1).all())
    }
    (out/'metryki_weryfikowane.json').write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(meta,ensure_ascii=False,indent=2))
    # minimal data table
    st=df.assign(pos=df.groupby('planned_phase').cumcount()).groupby('planned_phase').apply(lambda g: pd.Series({'faza':g.phase_name.iloc[0],'zadane':('MAX' if int(g.target_fps.iloc[0])==MAX else str(int(g.target_fps.iloc[0]))),'srednia_po_2_probkach_fps':round(g.iloc[2:].fps.mean(),2),'maks_fps':int(g.fps.max()),'probek':len(g)}),include_groups=False)
    st.to_csv(out/'tabela_faz.csv',encoding='utf-8-sig')

if __name__=='__main__':
    ap=argparse.ArgumentParser(description='Wykresy i kontrola wynikow CAN SilesiaSat1 OBC')
    ap.add_argument('csv',type=Path,help='Sciezka do samples.csv')
    ap.add_argument('--outdir',type=Path,default=Path('wykresy_do_pracy'))
    args=ap.parse_args()
    build(args.csv,args.outdir)
