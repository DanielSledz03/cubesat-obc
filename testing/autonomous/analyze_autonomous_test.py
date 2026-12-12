#!/usr/bin/env python3
"""Analyze an actual run directory; optionally recover the original SD audit."""
from __future__ import annotations
import argparse, csv, fcntl
from collections import Counter
from pathlib import Path
from autonomous_model import Ledger, atomic_csv


def missing_ranges(expected,actual,start=0):
    previous=start-1
    for n in sorted(set(x for x in actual if start<=x<start+expected)):
        if n>previous+1:yield previous+1,n-1
        previous=n
    if previous<start+expected-1:yield previous+1,start+expected-1

def analyze(ledger,fmt='svg'):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    p=ledger.p;summary=ledger.checkpoint();out=ledger.path/'analysis';out.mkdir(exist_ok=True)
    atomic_csv(out/'analysis_summary.csv',list(summary),[summary])
    atomic_csv(out/'metrics.csv',['metric','value'],[dict(metric=k,value=v) for k,v in summary.items()])
    errors=Counter((x['level'],x['event_code']) for x in ledger.events+ledger.host_events if x['level'] in ('WARNING','ERROR','CRITICAL'))
    atomic_csv(out/'errors_by_type.csv',['level','event_code','count'],[dict(level=k[0],event_code=k[1],count=v) for k,v in sorted(errors.items())])
    tasks=[]
    for im in ledger.image_rows():
        if im['status']!='OK':tasks.append(dict(task_type='image',start=im['orbit_cycle'],end=im['orbit_cycle'],status=im['status'],description=im.get('error','Not completed')))
    for a,b in missing_ranges(summary['telemetry_expected'],ledger.seq_seen):tasks.append(dict(task_type='telemetry_slot',start=a,end=b,status='MISSING',description='No verified SD telemetry record'))
    for a,b in missing_ranges(summary['cycles_expected'],ledger.started,1):tasks.append(dict(task_type='cycle_start',start=a,end=b,status='MISSING',description='No OBC cycle start record'))
    for a,b in missing_ranges(summary['cycles_full_expected'],ledger.completed,1):tasks.append(dict(task_type='cycle_end',start=a,end=b,status='MISSING',description='No OBC cycle end record'))
    atomic_csv(out/'missing_tasks.csv',['task_type','start','end','status','description'],tasks)
    epoch=ledger.epoch
    def elapsed(up):return (int(up)-epoch)/3600000 if epoch is not None else None
    def save(name,fig,ax,title,xlabel,ylabel,has_data=True):
        ax.set(title=title,xlabel=xlabel,ylabel=ylabel);ax.grid(alpha=.25)
        if not has_data:ax.text(.5,.5,'No verified data',transform=ax.transAxes,ha='center',va='center')
        fig.tight_layout();fig.savefig(out/f'{name}.{fmt}',dpi=160);plt.close(fig)
    t=[r for r in ledger.tele if epoch is not None]
    fig,ax=plt.subplots(figsize=(11,4.5))
    for key,label in [('ntc_mcu_c','MCU'),('ntc_sd_c','microSD')]:
        x=[elapsed(r['obc_uptime_ms']) for r in t];y=[float(r[key]) if r[key]!='' else float('nan') for r in t]
        if x:ax.plot(x,y,label=label,lw=.9)
    if t:ax.legend()
    save('01_temperatures',fig,ax,'Thermistor temperatures','OBC elapsed time [h]','Temperature [°C]',bool(t))
    fig,ax=plt.subplots(figsize=(11,4.5));intervals=[(elapsed(b['obc_uptime_ms']),(b['obc_uptime_ms']-a['obc_uptime_ms'])/1000) for a,b in zip(t,t[1:]) if a['boot_id']==b['boot_id']]
    if intervals:ax.plot([x for x,_ in intervals],[y for _,y in intervals],'.',ms=2,label='Measured interval');ax.axhline(p['period_ms']/1000,ls='--',label='Configured interval');ax.legend()
    save('02_telemetry_intervals',fig,ax,'Intervals between verified SD samples','OBC elapsed time [h]','Interval [s]',bool(intervals))
    fig,ax=plt.subplots(figsize=(11,4.5));ims=ledger.image_rows();x=[r['orbit_cycle'] for r in ims]
    if x:
        for offset,label,vals in [(-.27,'Scheduled',[1]*len(x)),(-.09,'Saved',['sd_saved_ms' in r for r in ims]),(.09,'Transmitted',['can_end_ms' in r for r in ims]),(.27,'Verified',[r['status']=='OK' for r in ims])]:ax.bar([a+offset for a in x],vals,width=.18,label=label)
        ax.set_ylim(0,1.15);ax.legend(ncols=2)
    save('03_images_per_cycle',fig,ax,'Image tasks per orbital cycle','Orbital cycle','Number of images',bool(x))
    fig,ax=plt.subplots(figsize=(11,5));any_stage=False
    for a,b,label in [('request_ms','power_on_ack_ms','Relay request → ON ACK'),('power_on_ack_ms','camera_ready_ms','Boot → PONG'),('capture_start_ms','capture_end_observed_ms','SNAP → PHOTO header'),('uart_start_ms','uart_end_ms','UART → CRC OK'),('uart_end_ms','sd_saved_ms','CRC OK → JPEG saved'),('can_start_ms','can_end_ms','CAN transfer incl. pauses')]:
        pts=[(r['orbit_cycle'],(r[b]-r[a])/1000) for r in ims if a in r and b in r and r[b]>=r[a]]
        if pts:ax.plot([x for x,_ in pts],[y for _,y in pts],'.-',ms=3,label=label);any_stage=True
    if any_stage:ax.legend(ncols=2,fontsize=8)
    save('04_imaging_stages',fig,ax,'Observed durations of image stages','Orbital cycle','Duration [s]',any_stage)
    fig,ax=plt.subplots(figsize=(11,5));timeline=[]
    for e in ledger.events+ledger.host_events:
        if e['event_code']=='MODE' or e['level'] in ('ERROR','CRITICAL') or e['event_code']=='RESTART':
            up=e.get('obc_uptime_ms');boot=e.get('boot_id');code=e['event_code']
            # Uptime after reboot belongs to a different clock. Use host
            # reception timestamp only for the separate host timeline CSV.
            if up not in ('',None) and epoch is not None and str(boot)==str(ledger.boot):timeline.append((elapsed(up),code,e['level']))
    names=sorted({code for _,code,_ in timeline})
    for i,code in enumerate(names):
        points=[x for x,c,_ in timeline if c==code];ax.scatter(points,[i]*len(points),s=12)
    ax.set_yticks(range(len(names)),names,fontsize=8)
    save('05_events_timeline',fig,ax,'OBC events and mode changes (same boot)','OBC elapsed time [h]','Event',bool(timeline))
    # Host-time graph includes actual restart detection even on a new boot.
    from datetime import datetime
    host_start=datetime.fromisoformat(ledger.meta['host_start']);host=[]
    for e in ledger.host_events:
        if e['event_code']=='RESTART' or e['level'] in ('ERROR','CRITICAL','WARNING'):
            host.append(((datetime.fromisoformat(e['host_timestamp'])-host_start).total_seconds()/3600,e['event_code']))
    fig,ax=plt.subplots(figsize=(11,4.5));names=sorted({c for _,c in host})
    for i,c in enumerate(names):
        points=[x for x,k in host if k==c];ax.scatter(points,[i]*len(points),s=16)
    ax.set_yticks(range(len(names)),names,fontsize=8)
    save('06_host_errors_restarts',fig,ax,'Host-observed errors and restarts','Host elapsed time [h]','Event',bool(host))
    return out,summary

def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('run_directory',type=Path);ap.add_argument('--sd-journal',type=Path,help='Recover original XXXXXXXX.JRN after safe shutdown');ap.add_argument('--format',choices=('svg','png'),default='svg');a=ap.parse_args()
    with (a.run_directory/'.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);ledger=Ledger(a.run_directory)
        if a.sd_journal:ledger.import_sd(a.sd_journal)
        out,s=analyze(ledger,a.format);print(f"{s['result']}: {out}")
if __name__=='__main__':main()
