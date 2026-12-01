"""Logistics 04 Supplier OTIF — weekly scorecard TEMPLATE generator (synthetic sample data only)."""
import random, datetime as dt, collections
from pathlib import Path
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.formatting.rule import CellIsRule
from openpyxl.utils import get_column_letter

PLANT_NAME = "Two-Facility Plant"
W_DAY, W_SLOT = 70, 30          # points
K_SHORT, K_OVER = 2.0, 1.0      # shortage penalised double vs over-delivery
SLOT_WINDOW_H = 2               # truck-slot window = slot ±2h
NAVY="1F3864"; H=Font(bold=True,color="FFFFFF"); HF=PatternFill("solid",fgColor=NAVY)
thin=Side(style="thin",color="BFBFBF"); B=Border(left=thin,right=thin,top=thin,bottom=thin)
RED=PatternFill("solid",fgColor="FFC7CE"); YEL=PatternFill("solid",fgColor="FFEB9C"); GRN=PatternFill("solid",fgColor="C6EFCE")

def header(ws,row,cols):
    for i,c in enumerate(cols,1):
        x=ws.cell(row,i,c); x.font=H; x.fill=HF; x.border=B
        x.alignment=Alignment(wrap_text=True,vertical="center",horizontal="center")
def widths(ws,w):
    for i,v in enumerate(w,1): ws.column_dimensions[get_column_letter(i)].width=v
def wdev(plan,rec):
    short=max(0,plan-rec); over=max(0,rec-plan); return K_SHORT*short+K_OVER*over, short, over
def acc(dev,plan): return max(0.0,1-dev/plan) if plan else 1.0

def synth(seed=7):
    random.seed(seed)
    sups=["Supplier A","Supplier B","Supplier C","Supplier D"]
    prof={"Supplier A":(0.93,0.95),"Supplier B":(0.80,0.88),"Supplier C":(0.97,0.99),"Supplier D":(0.85,0.82)}
    slots=["06:00","10:00","14:00","18:00","00:00"]
    days=[dt.date(2026,11,23)+dt.timedelta(d) for d in range(6)]
    lines=[]
    for k,s in enumerate(sups):
        parts=[(f"P{100+i+10*k:05d}",f"SAMPLE PART {chr(65+k)}-{i}") for i in range(6)]
        pot,pif=prof[s]
        for d in days:
            for sl in (slots if s!="Supplier C" else ["DAY"]):
                if s=="Supplier D" and random.random()<0.6: continue
                for p,pn in random.sample(parts,3):
                    plan=random.choice([96,120,144,168,240,300])
                    rec=plan if random.random()<pif else int(plan*random.choice([0.5,0.75,0.0]))
                    if random.random()<0.05: rec=int(plan*1.25)
                    late = rec>0 and random.random()>pot
                    lines.append(dict(s=s,d=d,sl=sl,p=p,pn=pn,plan=plan,rec=rec,in_slot=0 if late else rec))
    return sups,lines

def build(path, sups, lines, period="Week 48 (Mon 11/23 – Sat 11/28/2026)", issued="Mon 11/30/2026 08:00 EST", plant_name=PLANT_NAME):
    stats={}
    for s in sups:
        L=[l for l in lines if l['s']==s]
        day=collections.defaultdict(lambda:[0,0,0,0])   # plan, rec, slot_dev, slot_plan
        names={}
        for l in L:
            k=(l['d'],l['p']); names[l['p']]=l['pn']
            day[k][0]+=l['plan']; day[k][1]+=l['rec']
            day[k][2]+=wdev(l['plan'],l['in_slot'])[0]; day[k][3]+=l['plan']
        P=sum(v[0] for v in day.values())
        ddev=sum(wdev(v[0],v[1])[0] for v in day.values())
        sdev=sum(v[2] for v in day.values())
        da,sa=acc(ddev,P),acc(sdev,P)
        stats[s]=dict(day=day,names=names,P=P,R=sum(v[1] for v in day.values()),
            short=sum(wdev(v[0],v[1])[1] for v in day.values()),over=sum(wdev(v[0],v[1])[2] for v in day.values()),
            da=da,sa=sa,total=W_DAY*da+W_SLOT*sa,
            nshort=sum(1 for v in day.values() if v[1]<v[0]),nover=sum(1 for v in day.values() if v[1]>v[0]),n=len(day))
    wb=Workbook(); ws=wb.active; ws.title="Scorecard"
    ws["A1"]=f"{plant_name} — Weekly Supplier Delivery Scorecard (SAMPLE DATA)"; ws["A1"].font=Font(bold=True,size=14,color=NAVY)
    ws["A2"]=f"Period: {period}   |   Issued: {issued}   |   Plan = truck plan sent to supplier (incl. ADD)   |   Actual = WMS receipts"
    ws["A3"]="Score = Daily quantity accuracy (70) + Truck-slot adherence (30). Short qty penalised ×2, over qty ×1. Grade A ≥ 90 · B 80–89 · C 70–79 · D < 70."
    cols=["Rank","Supplier","Score\n(0–100)","Grade","vs last\nweek","Daily qty\naccuracy (70)","Slot\nadherence (30)","Ordered\nqty","Delivered\nqty","Short\nqty","Over\nqty","Part-days\nshort / total","Part-days\nover / total","Worst part (score)"]
    header(ws,5,cols); r=6
    for rank,s in enumerate(sorted(sups,key=lambda x:-stats[x]['total']),1):
        S=stats[s]; t=S['total']; g="A" if t>=90 else "B" if t>=80 else "C" if t>=70 else "D"
        worst=min(S['day'].items(),key=lambda kv:100*acc(wdev(kv[1][0],kv[1][1])[0],kv[1][0]))
        wsc=100*acc(wdev(worst[1][0],worst[1][1])[0],worst[1][0])
        row=[rank,s,round(t,1),g,"—",round(W_DAY*S['da'],1),round(W_SLOT*S['sa'],1),S['P'],S['R'],S['short'],S['over'],
             f"{S['nshort']} / {S['n']}",f"{S['nover']} / {S['n']}",f"{worst[0][1]} {S['names'][worst[0][1]]} ({wsc:.0f}, {worst[0][0]:%m/%d})"]
        for i,v in enumerate(row,1):
            c=ws.cell(r,i,v); c.border=B; c.alignment=Alignment(horizontal="left" if i in(2,14) else "center")
            if i in(8,9,10,11): c.number_format="#,##0"
        r+=1
    ws.conditional_formatting.add(f"C6:C{r-1}",CellIsRule(operator="greaterThanOrEqual",formula=["90"],fill=GRN))
    ws.conditional_formatting.add(f"C6:C{r-1}",CellIsRule(operator="lessThan",formula=["80"],fill=RED))
    notes=["How to read",
      "• Daily qty accuracy: per part per day, ordered vs delivered. 1 − (2×short + 1×over) / ordered, × 70.",
      f"• Slot adherence: same formula per planned truck slot, counting only qty received within slot ±{SLOT_WINDOW_H}h, × 30. Daily-pickup suppliers use the daily figure.",
      f"• Not scored: truck arrival / no-show (outside supplier control), changes made by {plant_name} after the plan was sent, plant holidays / quiet days, trucks cancelled by {plant_name}.",
      "• Detail tab: one row per date × supplier × part with ordered / delivered / score."]
    for i,n in enumerate(notes):
        c=ws.cell(r+1+i,1,n); c.font=Font(bold=(i==0),color="404040" if i else NAVY)
    widths(ws,[6,14,9,7,8,12,12,10,10,9,9,12,12,40]); ws.freeze_panes="A6"; ws.row_dimensions[5].height=44
    wd=wb.create_sheet("Detail")
    header(wd,1,["Date","Supplier","Part #","Part name","Ordered qty","Delivered qty","Diff\n(+over / −short)","Score\n(0–100)","Status"]); i=2
    for d in sorted({l['d'] for l in lines}):
        for s in sups:
            S=stats[s]
            for (dd,p),v in sorted(S['day'].items()):
                if dd!=d: continue
                dev,sh,ov=wdev(v[0],v[1]); sc=round(100*acc(dev,v[0]),1)
                st="OK" if v[0]==v[1] else ("SHORT" if sh else "OVER")
                for j,x in enumerate([d,s,p,S['names'][p],v[0],v[1],v[1]-v[0],sc,st],1):
                    c=wd.cell(i,j,x); c.border=B
                    if j==1: c.number_format="mm/dd ddd"
                    if j==7: c.number_format="+#,##0;-#,##0;0"
                i+=1
    wd.conditional_formatting.add(f"I2:I{i-1}",CellIsRule(operator="equal",formula=['"SHORT"'],fill=RED))
    wd.conditional_formatting.add(f"I2:I{i-1}",CellIsRule(operator="equal",formula=['"OVER"'],fill=YEL))
    widths(wd,[11,14,10,24,12,13,13,10,9]); wd.freeze_panes="A2"; wd.auto_filter.ref=f"A1:I{i-1}"; wd.row_dimensions[1].height=32
    wb.save(path); return stats

if __name__=="__main__":
    sups,lines=synth()
    out_path = Path(__file__).resolve().parent / "Supplier_Scorecard_TEMPLATE_SAMPLE_W48.xlsx"
    st=build(out_path,sups,lines)
    for s,S in st.items(): print(s,round(S['total'],1),f"day {S['da']:.1%} slot {S['sa']:.1%}")
