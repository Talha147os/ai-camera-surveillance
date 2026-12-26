"""Choose a local date to search indexed recordings."""
import calendar
from datetime import date
import sqlite3

from recording_library import month_counts


class Calendar:
    def __init__(self):
        self.month = date.today().replace(day=1)
        self.job = None

    def shift(self, step):
        y,m = divmod(self.month.year*12+self.month.month-1+step,12)
        if 1970<=y<=9999:
            self.month = date(y,m+1,1)
            if self.job:
                self.job.cancel()
            self.job=None

    def render(self, panel, canvas):
        from security_dashboard import text,WHITE,ACCENT,MUTED,SURFACE,BACKGROUND
        if not self.job:
            self.job=panel.pool.submit(month_counts,panel.database,self.month.year,self.month.month,0)
        counts={}
        message="Reading index..."
        if self.job.done():
            try:
                counts=self.job.result()
                message="Counts show events with a media reference. Some files may have expired."
            except (FileNotFoundError,sqlite3.Error,ValueError,OSError):
                message="No recording index available."
        panel.buttons.clear()
        canvas[:]=BACKGROUND
        text(canvas,self.month.strftime("%B %Y"),32,55,WHITE,.84)
        panel.button(canvas,582,29,147,"< Previous",("month",-1))
        panel.button(canvas,737,29,147,"Next >",("month",1))
        panel.button(canvas,892,29,192,"Back    C","calendar")
        for i,day in enumerate(calendar.day_abbr):
            text(canvas,day,48+i*152,105,MUTED,.55)
        for row,week in enumerate(calendar.monthcalendar(self.month.year,self.month.month)):
            for col,d in enumerate(week):
                if d:
                    x,y = 32+col*152,126+row*86
                    canvas[y:y+79,x:x+144]=SURFACE
                    text(canvas,str(d),x+13,y+27,WHITE,.56)
                    if d in counts:
                        text(canvas,str(counts[d])+" indexed",x+13,y+60,ACCENT,.45)
                    panel.buttons.append((x,y,144,79,("date",self.month.replace(day=d).isoformat())))
        text(canvas,message,32,689,MUTED,.49)
