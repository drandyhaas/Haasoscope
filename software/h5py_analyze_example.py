import h5py
import time
import matplotlib.pyplot as plt

f=h5py.File('Haasoscope_out_20210930-135106.h5',"r") # can get from https://www.dropbox.com/s/uzmqxn81o9c74e2/Haasoscope_out_20210930-135106.h5?dl=1
# Each event is a dataset named by its number; with the logic analyzer on, "N_logic" holds event N's raw logic bytes
# (one row per board, one byte per sample: bit l is logic input l)
events=[e for e in f.items() if e[0].isdigit()]
logic={int(name.split('_')[0]):ds for name,ds in f.items() if name.endswith('_logic')}
nevents=len(events) #number of events stored
print(nevents,"events", "(with logic analyzer data)" if logic else "")
def mysort(val): return int(val[0])
events.sort(key=mysort)

xdata=[]
ydata=[]
starttime=time.time()
nevents=4 # limit to running over first N events
for evtindex in range(0,nevents):
    e=events[evtindex] #get the event
    if evtindex == 0: print("first event:", e)
    evtnum=int(e[0])
    data=e[1]
    nsamples=data.shape[-1]
    lendatashape=len(data.shape)
    etime=data.attrs.get("time")
    # also: data.attrs "sample_periods" (ns between samples, for each channel), "trigger_position" (ns), "num_samples"
    for chan in range(0,4):
        if lendatashape == 3:
            xdata = data[chan][0] # the times in ns (in files from before 2026-12, in the display's unit: ns, us or ms)
            # (events whose times didn't change since the previous one only store y data: reuse the last xdata)
            ydata = data[chan][1]
            print(evtindex,"event",evtnum,"time",etime,"nsamp",nsamples,"chan",chan,xdata,ydata)
        elif lendatashape == 2:
            ydata = data[chan]
            #print(evtindex,"event",evtnum,"time",etime,"nsamp",nsamples,"chan",chan,xdata,ydata)
        else: print("unknown data shape length",lendatashape,"!")
        if evtindex == 1:
            if chan == 0: plt.plot(xdata, ydata, label="chan 0")
            if chan == 1: plt.plot(xdata, ydata, label="chan 1")
    if evtnum in logic: print(evtindex,"event",evtnum,"logic bytes of board 0:",logic[evtnum][0][:16],"...")

f.close()
totaltime = time.time() - starttime
print("file closed... read",nevents,"events in",totaltime,"seconds")

plt.show()
