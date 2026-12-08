#!/usr/bin/env python3
"""control lights on X10 modules using the bottlerocket package"""

# system libraries
import os
from subprocess import Popen, PIPE
import datetime
import time
import re

# local libraries here
import db
from logit import logit
from config import config

# Define some consts
CONFIG=config()
LOCKFILE = CONFIG['path']['lockfile']

class LockObject():
    """use a file lock to avoid having multiple calls to br at the same time"""
    _lockfile = False
    def getlock(self):
        """acquire lock"""
        while os.access(LOCKFILE, os.F_OK):
            time.sleep(2)
        self._touch(LOCKFILE)
        return True

    def droplock(self):
        """release lock"""
        if self._lockfile:
            self._lockfile.close()
        if os.access(LOCKFILE, os.F_OK):
            os.unlink(LOCKFILE)
        else:
            return False
        return True

    def _touch(self, fname):
        """ensure lock file exists"""
        self._lockfile = open(fname, 'a', encoding="utf-8")

def get_light_list():
    """return a listg of light ids + names"""
    return db.get_light_list()


def dev_path(light):
    """shamefully this package is still using disk files to handle schedule overrides"""
    return CONFIG['path']['config'] + 'DEV' + str(light)

def get_light_state(light):
    """report if the schedule for a light is overridden or not"""
    status = 'Auto'
    devpath = dev_path(light)
    if os.path.exists(devpath):
        with open(devpath, 'rt', encoding="utf-8") as f:
            status = f.readline()
    return status.strip()


def apply_light_state(light, state):
    """call the br command (bottlerocket package) to send the sommand to the X10 module"""
    mylock = LockObject()
    mylock.getlock()
    cmd = f"-{state[1:2]}"
    brcmd = [CONFIG['path']['brcmd'], '-x', CONFIG['path']['brdevice'], '-c','I', '-r', '5', cmd, str(light)]
    brout = Popen(brcmd, stdout=PIPE).communicate()
    mylock.droplock()
    return ' '.join(brcmd)


def set_light_state(light, state):
    """ Turn a light on or off
    Record or clear status file
    Acquire a lock
    Set light state
    Drop lock

    Args:
    """
    retval = f"state {light} unchanged {state}"
    devpath = dev_path(light)
    if get_light_state(light) != state:
        if state == 'Auto':
            if os.path.exists(devpath):
                os.remove(devpath)
                retval = f"state {light} changed to Auto"
        elif state in ['Off', 'On']:
            with open(devpath, 'w', encoding="utf-8") as f:
                f.write(state)
            retval = apply_light_state(light, state)
        else:
            retval = f"Unknown STATE: {state}"
    return retval

def get_desired_light_states(light=-1):
    """return the current state of one light or all lights if no arg"""
    return db.get_desired_light_states(light)

def get_light_state_ids(light=-1):
    """return all the valid light ids"""
    return db.get_light_state_ids(light)

def get_light_schedule_detail(lightid):
    """returns all the schedule lines for a single light"""
    return db.get_light_schedule_detail(lightid)

def set_light_schedule_detail(lightid, hhcode, lightcode, month, day, weekday, on_time, off_time, is_new):
    """create or update a line item in the schedule"""
    return db.set_light_schedule_detail(lightid, hhcode, lightcode, month, day, weekday, on_time, off_time, is_new)

def delete_light_schedule_detail(lightid):
    """delete one line item from the database"""
    return db.delete_light_schedule_detail(lightid)

def date_match(light_schedule):
    """match current date and time against a single line item of a light schedule, return True if the match succeeds"""
    month = False
    weekday = False
    day = False
    hour = False
    monthmatch = light_schedule['monthmatch']
    try:
        if monthmatch == '*':
            month = True
        else:
            for monthset in monthmatch.split(','):
                if '-' in monthset:
                    (first, last) = monthset.split('-')
                    if int(first) <= datetime.datetime.now().month and int(last) >= datetime.datetime.now().month:
                        month = True
                else:
                    if int(monthset) == datetime.datetime.now().month:
                        month = True
    except Exception as ex:
        logit(f"Unable to parse month match {monthmatch} {ex}")
        month = False
    weekdaymatch = light_schedule['weekdaymatch']
    try:
        if weekdaymatch == '*':
            weekday = True
        else:
            for dayset in weekdaymatch.split(','):
                if '-' in dayset:
                    (first, last) = dayset.split('-')
                    if int(first) <= datetime.datetime.now().weekday() and int(last) >= datetime.datetime.now().weekday():
                        weekday = True
                else:
                    if int(dayset) == datetime.datetime.now().weekday():
                        weekday = True
    except Exception as ex:
        logit(f"Unable to parse weekday match {weekdaymatch} because {ex}")
        weekday = False
    daymatch = light_schedule['daymatch']
    try:
        if daymatch == '*':
            day = True
        else:
            for dayset in daymatch.split(','):
                if '-' in dayset:
                    (first, last) = dayset.split('-')
                    if int(first) <= datetime.datetime.now().day and int(last) >= datetime.datetime.now().day:
                        day = True
                else:
                    if int(dayset) == datetime.datetime.now().day:
                        day = True
    except Exception as ex:
        logit(f"Unable to parse date match {daymatch} because {ex}")
        day = False
    try:
        curtime = datetime.datetime.now().strftime('%H%M')
        if light_schedule['turnon'] <= curtime and light_schedule['turnoff'] >= curtime:
            hour = True
    except Exception as ex:
        logit(f"Unable to parse hour match {light_schedule['turnon']} {light_schedule['turnoff']} {ex}")
        hour = False
    override = get_light_state(light_schedule['lightcode'])
    if re.match('Auto',override):
        return month and weekday and day and hour
    return re.match('On',override)

def monthmatchcheck(monthmatch):
    """test month match spec"""
    month = True
    try:
        if monthmatch == '*':
            month = True
        else:
            for monthset in monthmatch.split(','):
                if '-' in monthset:
                    (first, last) = monthset.split('-')
                    if int(first) < 1 or int(last) > 12:
                        month = False
                else:
                    if int(monthset) < 1 or int(monthset) > 12:
                        month = False
    except Exception as ex:
        logit(f"Unable to parse month match {monthmatch} {ex}")
        month = False
    return month

def lightsched(cgi_options):
    """create input form to update a schedule line item"""
    retval = []
    monthmatch = '*'
    daymatch = '*'
    weekdaymatch = '*'
    turnon = 'HHMM'
    turnoff = 'HHMM'
    pickalight = -1
    if cgi_options:
        if 'PICKALIGHT' in cgi_options:
            pickalight = int(cgi_options['PICKALIGHT'])
        if 'MONTHMATCH' in cgi_options:
            monthmatch = cgi_options['MONTHMATCH']
        if 'DAYMATCH' in cgi_options:
            daymatch = cgi_options['DAYMATCH']
        if 'WEEKDAYMATCH' in cgi_options:
            weekdaymatch = cgi_options['WEEKDAYMATCH']
        if 'TURNON' in cgi_options:
            turnon = cgi_options['TURNON']
        if 'TURNOFF' in cgi_options:
            turnoff = cgi_options['TURNOFF']
        if 'MAKENEW' in cgi_options and 'PICKALIGHT' in cgi_options and pickalight > -1:
            valid = True
            if not monthmatchcheck(monthmatch):
                valid = False
                retval.append(f"{monthmatch} is not a valid month spec")
            nextlight = pickalight
            if valid:
                result = db.set_light_schedule_detail(lightid=False, hhcode='I', lightcode=nextlight, month=monthmatch, day=daymatch, weekday=weekdaymatch, on_time=turnon, off_time=turnoff, is_new=True)
                retval.append(f"Added new item to schedule {result}<BR>")
    retval.append("<HR/><FORM METHOD=POST><SELECT NAME='PICKALIGHT' ID='PICKALIGHT' onChange='showOneLightSchedule();'>")
    retval.append("<OPTION VALUE='-1'>Choose a light</OPTION>")
    lights = get_light_list()
    for nextlight in lights:
        selected = ''
        if nextlight == pickalight:
            selected = ' SELECTED'
        retval.append(f"<OPTION VALUE='{nextlight}'{selected}>{lights[nextlight]}</OPTION>")
    retval.append('</SELECT><DIV STYLE="visibility:hidden;" ID=DIVSCHED><HR/>Schedules<BR>')
    retval.append('<SELECT NAME=SCHEDLIST ID="SCHEDLIST" SIZE=10 onChange="showScheduleItem();"></SELECT>')
    retval.append('<HR/>Modify<BR><TABLE>')
    retval.append(f'<TR><TH>Month</TH><TD CLASS="borderless"><INPUT TYPE=TEXT ID=MONTHMATCH VALUE={monthmatch} onChange="showNewButton();"></TD></TR>')
    retval.append(f'<TR><TH>Day</TH><TD CLASS="borderless"><INPUT TYPE=TEXT ID=DAYMATCH VALUE={daymatch} onChange="showNewButton();"></TD></TR>')
    retval.append(f'<TR><TH>Weekday</TH><TD CLASS="borderless"><INPUT TYPE=TEXT ID=WEEKDAYMATCH VALUE={weekdaymatch} onChange="showNewButton();"></TD></TR>')
    retval.append(f'<TR><TH>Time On</TH><TD CLASS="borderless"><INPUT TYPE=TEXT ID=TURNON VALUE={turnon} onChange="showNewButton();"></TD></TR>')
    retval.append(f'<TR><TH>Time Off</TH><TD CLASS="borderless"><INPUT TYPE=TEXT ID=TURNOFF VALUE={turnoff} onChange="showNewButton();"></TD></TR>')
    retval.append('</TABLE>')
    retval.append('<INPUT TYPE=BUTTON ID="MAKENEW" VALUE=New onClick="submitScheduleUpdate(true)">')
    retval.append('<INPUT TYPE=BUTTON ID="UPDATE" VALUE=Update onClick="submitScheduleUpdate(false)" STYLE="visibility:hidden;">')
    retval.append('<INPUT TYPE=BUTTON ID="DELETE" VALUE=Delete onClick="deleteScheduleItem()" STYLE="visibility:hidden;">')
    retval.append('</DIV></FORM>')
    return '\n'.join(retval)

def next_light_state(nextlight):
    """process light state, assuming off until proven otherwise"""
    current_state = get_light_state(nextlight)
    new_state = "Off"
    if re.match('Auto', current_state):
        for nextrow in get_light_state_ids(nextlight):
            if date_match(get_light_schedule_detail(nextrow)):
                new_state = "On"
        current_state=new_state
    return current_state

def process_light_schedule(nextlight):
    """process next light and send command to update it"""
    apply_light_state(nextlight, next_light_state(nextlight))

def check_router():
    """check if internet is reachable, reset router if not"""
    do_reset = True
    for check_site in ['1.1.1.1', '8.8.8.8', '9.9.9.9']:
        if os.system("ping -qc 3 " + check_site) == 0:
            do_reset = False
            break
    if do_reset:
        logit("Resetting router")
        apply_light_state(16, 'Off')
        time.sleep(5)
        apply_light_state(16, 'On')

if __name__ == '__main__':
    light_list = get_light_list()
    for nxtlight in light_list:
        process_light_schedule(nxtlight)
        time.sleep(5)
    check_router()
