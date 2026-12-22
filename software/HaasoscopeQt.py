# -*- coding: utf-8 -*-
"""
pyqtgraph widget with UI template created with Qt Designer
"""

import numpy as np
import sys, time, traceback, os
from contextlib import contextmanager
from serial import SerialException
import PyQt5.QtCore # (first: pyqtgraph then uses PyQt5, which this needs, even if PyQt6 is installed too)
import pyqtgraph as pg
from pyqtgraph.Qt import QtCore, QtWidgets, QtGui, loadUiType
import h5py

@contextmanager
def signalsblocked(*widgets): # set widgets to show a state without their handlers acting on it
    old = [w.blockSignals(True) for w in widgets]
    try: yield
    finally:
        for w, o in zip(widgets, old): w.blockSignals(o)

here = os.path.dirname(os.path.abspath(__file__)) # (the .ui files are next to this file, wherever it is run from)

# Define fft window class from template
FFTWindowTemplate, FFTTemplateBaseClass = loadUiType(os.path.join(here,"HaasoscopeFFT.ui"))
class FFTWindow(FFTTemplateBaseClass):
    def __init__(self):
        FFTTemplateBaseClass.__init__(self)
        self.ui = FFTWindowTemplate()
        self.ui.setupUi(self)
        self.ui.plot.setLabel('bottom', 'Freq (MHz)')
        self.ui.plot.setLabel('left', '|Y(freq)|')
        self.ui.plot.showGrid(x=True, y=True, alpha=1.0)
        self.ui.plot.setRange(xRange=(0.0, 65.0))
        self.ui.plot.setBackground('w')
        c = (10, 10, 10)
        self.fftpen = pg.mkPen(color=c)  # add linewidth=0.5, alpha=.5
        self.fftline = self.ui.plot.plot(pen=self.fftpen, name="fft_plot")
        self.fftlastTime = time.time() - 10
        self.fftyrange = 1

# Define persist window class from template
PersistWindowTemplate, PersistTemplateBaseClass = loadUiType(os.path.join(here,"HaasoscopePersist.ui"))
class PersistWindow(PersistTemplateBaseClass):
    def __init__(self):
        PersistTemplateBaseClass.__init__(self)
        self.ui = PersistWindowTemplate()
        self.ui.setupUi(self)
        self.ui.plot.setLabel('bottom', 'Time')
        self.ui.plot.setLabel('left', 'Volts')
        self.ui.plot.showGrid(x=True, y=True, alpha=1.0)
        self.ui.plot.setBackground('w')

# Define main window class from template
WindowTemplate, TemplateBaseClass = loadUiType(os.path.join(here,"Haasoscope.ui"))
class MainWindow(TemplateBaseClass):
    def __init__(self):
        TemplateBaseClass.__init__(self)
        
        # Create the main window
        self.ui = WindowTemplate()
        self.ui.setupUi(self)
        self.ui.runButton.clicked.connect(self.dostartstop)
        self.ui.actionRecord.triggered.connect(self.record)
        self.ui.verticalSlider.valueChanged.connect(self.triggerlevelchanged)
        self.ui.verticalSlider2.valueChanged.connect(self.triggerlevel2changed)
        self.ui.thresh2Check.clicked.connect(self.thresh2)
        self.ui.horizontalSlider.valueChanged.connect(self.triggerposchanged)
        self.ui.rollingButton.clicked.connect(self.rolling)
        self.ui.singleButton.clicked.connect(self.single)
        self.ui.timeslowButton.clicked.connect(self.timeslow)
        self.ui.timefastButton.clicked.connect(self.timefast)
        self.ui.risingedgeCheck.stateChanged.connect(self.risingfalling)
        self.ui.exttrigCheck.stateChanged.connect(self.exttrig)
        self.ui.totBox.valueChanged.connect(self.tot)
        self.ui.coinBox.valueChanged.connect(self.coin)
        self.ui.cointimeBox.valueChanged.connect(self.cointime)
        self.ui.autorearmCheck.stateChanged.connect(self.autorearm)
        self.ui.noselftrigCheck.stateChanged.connect(self.noselftrig)
        self.ui.avgCheck.stateChanged.connect(self.avg)
        self.ui.logicCheck.stateChanged.connect(self.logic)
        self.ui.highresCheck.stateChanged.connect(self.highres)
        self.ui.usb2Check.stateChanged.connect(self.usb2)
        self.ui.gridCheck.stateChanged.connect(self.grid)
        self.ui.markerCheck.stateChanged.connect(self.marker)
        self.ui.resampBox.valueChanged.connect(self.resamp)
        self.ui.upposButton.clicked.connect(self.uppos)
        self.ui.downposButton.clicked.connect(self.downpos)
        self.ui.chanBox.valueChanged.connect(self.selectchannel)
        self.ui.dacBox.valueChanged.connect(self.setlevel)
        self.ui.minidisplayCheck.stateChanged.connect(self.minidisplay)
        self.ui.acdcCheck.stateChanged.connect(self.acdc)
        self.ui.gainCheck.stateChanged.connect(self.gain)
        self.ui.supergainCheck.stateChanged.connect(self.supergain)
        self.ui.actionRead_from_file.triggered.connect(self.actionRead_from_file)
        self.ui.actionStore_to_file.triggered.connect(self.actionStore_to_file)
        self.ui.actionOutput_clk_left.triggered.connect(self.actionOutput_clk_left)
        self.ui.actionAllow_same_chan_coin.triggered.connect(self.actionAllow_same_chan_coin)
        self.ui.actionDo_autocalibration.triggered.connect(self.actionDo_autocalibration)
        self.ui.actionUpdate_firmware.triggered.connect(self.actionUpdate_firmware)
        self.ui.chanonCheck.stateChanged.connect(self.chanon)
        self.ui.slowchanonCheck.stateChanged.connect(self.slowchanon)
        self.ui.trigchanonCheck.stateChanged.connect(self.trigchanon)
        self.ui.oversampCheck.clicked.connect(self.oversamp)
        self.ui.overoversampCheck.clicked.connect(self.overoversamp)
        self.ui.decodeCheck.clicked.connect(self.decode)
        self.ui.fftCheck.clicked.connect(self.fft)
        self.ui.persistCheck.clicked.connect(self.persist)
        self.ui.drawingCheck.clicked.connect(self.drawing)
        self.db=False
        self.lastTime = time.time()
        self.fps = None
        self.lines = []
        self.otherlines = []
        self.savetofile=False # save scope data to file
        self.doh5=False # use the h5 binary file format
        self.numrecordeventsperfile=1000 # number of events in each file to record before opening new file
        self.timer = QtCore.QTimer()
        self.timer.timeout.connect(self.updateplot)
        self.timer2 = QtCore.QTimer()
        self.timer2.timeout.connect(self.drawtext)
        self.selectchannel()
        self.ui.statusBar.showMessage("Hello!")
        self.ui.plot.setBackground('w')
        self.show()

    def selectchannel(self):
        d.selectedchannel=self.ui.chanBox.value()
        ui=self.ui
        # The controls show the selected channel's settings: their handlers must not act on that (e.g. "Displayed"
        # would turn its "Triggering on" back on, and the offset box would send its value to the DAC)
        with signalsblocked(ui.dacBox, ui.minidisplayCheck, ui.acdcCheck, ui.gainCheck, ui.supergainCheck, ui.ohmCheck,
                            ui.usb2Check, ui.chanonCheck, ui.trigchanonCheck, ui.oversampCheck, ui.overoversampCheck):
            self.showchannelstate()

    def showchannelstate(self): # (part of selectchannel)
        self.ui.dacBox.setValue(d.chanlevel[d.selectedchannel].astype(int))

        if d.chanforscreen == d.selectedchannel:   self.ui.minidisplayCheck.setCheckState(QtCore.Qt.Checked)
        else:   self.ui.minidisplayCheck.setCheckState(QtCore.Qt.Unchecked)
        if d.acdc[d.selectedchannel]:   self.ui.acdcCheck.setCheckState(QtCore.Qt.Unchecked)
        else:   self.ui.acdcCheck.setCheckState(QtCore.Qt.Checked)
        if d.gain[d.selectedchannel]:   self.ui.gainCheck.setCheckState(QtCore.Qt.Unchecked)
        else:   self.ui.gainCheck.setCheckState(QtCore.Qt.Checked)
        if d.supergain[d.selectedchannel]:   self.ui.supergainCheck.setCheckState(QtCore.Qt.Unchecked)
        else:   self.ui.supergainCheck.setCheckState(QtCore.Qt.Checked)
        if d.havereadswitchdata: self.ui.supergainCheck.setEnabled(False)
        
        chanonboard = d.selectedchannel%HaasoscopeLibQt.num_chan_per_board
        theboard = HaasoscopeLibQt.num_board-1-int(d.selectedchannel/HaasoscopeLibQt.num_chan_per_board)

        if d.havereadswitchdata:
            if d.testBit(d.switchpos[theboard],chanonboard):   self.ui.ohmCheck.setCheckState(QtCore.Qt.Unchecked)
            else:   self.ui.ohmCheck.setCheckState(QtCore.Qt.Checked)
            
        if d.dousb:   self.ui.usb2Check.setCheckState(QtCore.Qt.Checked)
        else:   self.ui.usb2Check.setCheckState(QtCore.Qt.Unchecked)
        
        if len(self.lines)>0:
            if self.lines[d.selectedchannel].isVisible():   self.ui.chanonCheck.setCheckState(QtCore.Qt.Checked)
            else:   self.ui.chanonCheck.setCheckState(QtCore.Qt.Unchecked)
        if d.trigsactive[d.selectedchannel]:   self.ui.trigchanonCheck.setCheckState(QtCore.Qt.Checked)
        else:   self.ui.trigchanonCheck.setCheckState(QtCore.Qt.Unchecked)
        
        self.showoversampchecks()
        if d.selectedchannel%HaasoscopeLibQt.num_chan_per_board>1:   self.ui.oversampCheck.setEnabled(False)
        else:  self.ui.oversampCheck.setEnabled(True)
        
        if d.selectedchannel%HaasoscopeLibQt.num_chan_per_board>0:  self.ui.overoversampCheck.setEnabled(False)
        else:   self.ui.overoversampCheck.setEnabled(True)

    def showboardstate(self): # make all the controls show the library's (so the boards') settings, after startup or a -script
        ui=self.ui
        with signalsblocked(ui.highresCheck, ui.autorearmCheck, ui.noselftrigCheck, ui.exttrigCheck, ui.logicCheck,
                            ui.avgCheck, ui.risingedgeCheck, ui.totBox):
            ui.highresCheck.setChecked(bool(d.dohighres))
            ui.autorearmCheck.setChecked(bool(d.autorearm))
            chain = HaasoscopeLibQt.num_board>1 # (the boards must arm together: see toggleautorearm)
            ui.autorearmCheck.setEnabled(not chain or bool(d.autorearm))
            if chain: ui.autorearmCheck.setToolTip(d.autorearmnote)
            ui.noselftrigCheck.setChecked(bool(d.noselftrig))
            ui.exttrigCheck.setChecked(bool(d.useexttrig))
            ui.logicCheck.setChecked(bool(d.dologicanalyzer))
            ui.avgCheck.setChecked(bool(d.average))
            ui.risingedgeCheck.setChecked(not d.fallingedge)
            ui.totBox.setValue(int(d.triggertimethresh))
        ui.rollingButton.setChecked(bool(d.rolltrigger))
        ui.rollingButton.setText("Rolling/Auto" if d.rolltrigger else "Normal")
        self.selectchannel()

    def oversamp(self):
        ch = d.selectedchannel
        if d.oversamp(ch)>=0:
            self.prepareforsamplechange()
            self.timechanged()
            self.showmergedchan(ch+2, d.dooversample[ch]==0) # oversampling merges chan+2 into this channel
        self.showoversampchecks() # the library may have refused: show what it did

    def overoversamp(self):
        ch = d.selectedchannel
        if d.overoversamp()>=0:
            self.prepareforsamplechange()
            self.timechanged()
            self.showmergedchan(ch+1, d.dooversample[ch]!=9) # over-oversampling also merges chan+1 into this channel
        self.showoversampchecks()

    def showmergedchan(self, chan, show): # show and trigger on a channel again, or hide it and stop triggering on it
        self.lines[chan].setVisible(bool(show))
        if bool(d.trigsactive[chan]) != show: d.toggletriggerchan(chan)

    def showoversampchecks(self):
        self.ui.oversampCheck.setChecked(bool(d.dooversample[d.selectedchannel]>0))
        self.ui.overoversampCheck.setChecked(bool(d.dooversample[d.selectedchannel]>=9))
    
    def chanon(self):
        if self.ui.chanonCheck.checkState() == QtCore.Qt.Checked:
            self.lines[d.selectedchannel].setVisible(True)
            self.ui.trigchanonCheck.setCheckState(QtCore.Qt.Checked)
        else:
            self.lines[d.selectedchannel].setVisible(False)
            self.ui.trigchanonCheck.setCheckState(QtCore.Qt.Unchecked)
        
    def trigchanon(self):
        if self.ui.trigchanonCheck.checkState() == QtCore.Qt.Checked:
            if not d.trigsactive[d.selectedchannel]: d.toggletriggerchan(d.selectedchannel)
        else:
            if d.trigsactive[d.selectedchannel]: d.toggletriggerchan(d.selectedchannel)
    
    def slowchanon(self):
        maxchan=self.ui.slowchanBox.value()+HaasoscopeLibQt.num_chan_per_board*HaasoscopeLibQt.num_board
        if self.ui.slowchanonCheck.checkState() == QtCore.Qt.Checked:
            self.lines[maxchan].setVisible(True)
        else:
            self.lines[maxchan].setVisible(False)
    
    def acdc(self):
        if self.ui.acdcCheck.checkState() == QtCore.Qt.Checked: #ac coupled
            if d.acdc[d.selectedchannel]:
                d.setacdc()
        if self.ui.acdcCheck.checkState() == QtCore.Qt.Unchecked: #dc coupled
            if not d.acdc[d.selectedchannel]:
                d.setacdc()
    
    def gain(self):
        if self.ui.gainCheck.checkState() == QtCore.Qt.Checked: #x10
            if d.gain[d.selectedchannel]:
                d.tellswitchgain(d.selectedchannel)
        if self.ui.gainCheck.checkState() == QtCore.Qt.Unchecked: #x1
            if not d.gain[d.selectedchannel]:
                d.tellswitchgain(d.selectedchannel)
 
    def supergain(self):
        if self.ui.supergainCheck.checkState() == QtCore.Qt.Checked: #x100
            if d.supergain[d.selectedchannel]:
                d.togglesupergainchan(d.selectedchannel)
        if self.ui.supergainCheck.checkState() == QtCore.Qt.Unchecked: #x1
            if not d.supergain[d.selectedchannel]:
                d.togglesupergainchan(d.selectedchannel)
                   
    def minidisplay(self):
        if self.ui.minidisplayCheck.checkState()==QtCore.Qt.Checked:
            if d.chanforscreen != d.selectedchannel:
                d.tellminidisplaychan(d.selectedchannel)

    def posamount(self):
        amount=10
        modifiers = app.keyboardModifiers()
        if modifiers == QtCore.Qt.ShiftModifier:
            amount*=5
        elif modifiers == QtCore.Qt.ControlModifier:
            amount/=10
        return amount
    def uppos(self):
        d.adjustvertical(True,self.posamount())
        self.ui.dacBox.setValue(d.chanlevel[d.selectedchannel].astype(int))
    def downpos(self):
        d.adjustvertical(False,self.posamount())
        self.ui.dacBox.setValue(d.chanlevel[d.selectedchannel].astype(int))
    def setlevel(self):
        if d.chanlevel[d.selectedchannel] != self.ui.dacBox.value():
            d.chanlevel[d.selectedchannel] = self.ui.dacBox.value()
            d.rememberdacvalue()
            d.setdacvalue()
    
    def wheelEvent(self, event): #QWheelEvent
        if hasattr(event,"delta"):
            if event.delta()>0: self.uppos()
            else: self.downpos()
        elif hasattr(event,"angleDelta"):
            if event.angleDelta()>0: self.uppos()
            else: self.downpos()
    
    def keyPressEvent(self, event):
        if event.key()==QtCore.Qt.Key_Up: self.uppos()
        if event.key()==QtCore.Qt.Key_Down: self.downpos()
        if event.key()==QtCore.Qt.Key_Left: self.timefast()
        if event.key()==QtCore.Qt.Key_Right: self.timeslow()
        # (I stepped the selected board's clock phase and C toggled the fast USB2 cross-check, which stopped
        # acquisition without -fastusb: removed, so a stray key press can't do that. d.increment_clk_phase and
        # d.toggle_checkfastusbwriting remain for scripts.)

    def actionRead_from_file(self):
        d.readcalib()
        
    def actionStore_to_file(self):
        d.storecalib()

    def actionDo_autocalibration(self):
        print("starting autocalibration")
        d.autocalibchannel=0

    def actionUpdate_firmware(self):
        # Write the firmware image that comes with this software (or one chosen) to the boards' flash over serial
        # (firmware 34+; see libs/firmwareupdate.py), or over their USB2 hats when the commands go there (firmware
        # 35+), boot it, and keep it for power-ups once it runs. The boards' factory firmware stays as a fallback.
        from libs import firmwareupdate
        mb = QtWidgets.QMessageBox
        if d.serport=="" or not hasattr(d,'ser'):
            mb.information(self, "Update firmware", "No board is connected."); return
        if d.minfirmwareversion<firmwareupdate.FIRSTV9: # (don't send them to the v9 boards' firmware: other wiring)
            mb.information(self, "Update firmware", "A board has firmware %d, a v8 board's. It can't be updated: this "
                "software's firmware is only for v9 boards, whose wiring is different, and must not be put on a v8 board. "
                "This software works with the firmware it has." % d.minfirmwareversion); return
        if d.minfirmwareversion<34:
            mb.information(self, "Update firmware", "The boards have firmware %d. Updates need firmware "
                "34 or later, flashed once over JTAG: max10_adc_firmware/output_files/serial1.pof (for v9 boards; see "
                "the README)." % d.minfirmwareversion); return
        rpd = firmwareupdate.DEFAULT_RPD
        if not os.path.exists(rpd):
            rpd, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Firmware image", here, "Firmware images (*_cfm1_auto.rpd);;All files (*)")
            if not rpd: return
        built = time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(rpd)))
        n = HaasoscopeLibQt.num_board
        if mb.question(self, "Update firmware", "Write the firmware in\n%s\n(built %s) to %s, now running firmware %d?\n\n"
                "This takes about %s per board. The board's factory firmware stays in its flash as a fallback, "
                "and is what it loads if the update is cancelled or fails. Afterwards, restart this software."
                % (rpd, built, "the board" if n==1 else "the %d boards"%n, d.minfirmwareversion, "5 s" if d.hatlink else "20 s"),
                mb.Yes | mb.No, mb.No) != mb.Yes: return
        if not d.paused: self.dostartstop()
        progress = QtWidgets.QProgressDialog("Starting...", "Cancel", 0, 1000, self)
        progress.setWindowTitle("Update firmware")
        progress.setWindowModality(QtCore.Qt.WindowModal)
        progress.setMinimumDuration(0)
        progress.setAutoClose(False); progress.setAutoReset(False)
        progress.show()
        def onprogress(text, done, total):
            progress.setLabelText(text)
            progress.setValue(int(1000*done/max(total,1)))
            QtWidgets.QApplication.processEvents()
            return not progress.wasCanceled()
        self._busy = True # (keep the timers' handlers off the serial port)
        try:
            versions = d.updatefirmware(rpd, onprogress)
            ok, text = True, "Done: " + ", ".join("board %d now runs firmware %d" % bv for bv in versions.items()) + \
                ".\n\nRestart this software to use it."
        except firmwareupdate.UpdateError as e:
            ok, text = False, "The update didn't finish: %s.\n\nRestart this software before going on." % e
        except Exception as e:
            traceback.print_exc()
            ok, text = False, "The update failed: %s.\n\nRestart this software before going on." % e
        finally:
            self._busy = False
            progress.close()
        print("Update firmware:", text.replace("\n\n"," "))
        (mb.information if ok else mb.warning)(self, "Update firmware", text)
        self.ui.runButton.setEnabled(False) # (the boards need init again)

    def actionOutput_clk_left(self):
        d.toggle_clk_last()

    def actionAllow_same_chan_coin(self):
        d.toggle_allow_same_chan_coin()

    def exttrig(self):
        d.toggleuseexttrig()
         
    def tot(self):
        d.triggertimethresh = self.ui.totBox.value()
        d.settriggertime(d.triggertimethresh)

    def coin(self):
        d.settrigcoin(self.ui.coinBox.value())
    def cointime(self):
        d.settrigcointime(self.ui.cointimeBox.value())
        
    def autorearm(self):
        d.toggleautorearm()
        if self.ui.autorearmCheck.isChecked()!=bool(d.autorearm): self.showboardstate() # (not with several boards)

    def noselftrig(self):
        d.donoselftrig()
        if self.ui.noselftrigCheck.isChecked()!=bool(d.noselftrig): self.showboardstate() # (the boards' firmware can't do it)

    def avg(self):
        d.average = not d.average
        print("average",d.average)
        
    def logic(self):
        d.togglelogicanalyzer()
        if d.dologicanalyzer:
            for li in np.arange(d.num_logic_inputs):
                c=(0,0,0)
                pen = pg.mkPen(color=c) # add linewidth=1.7, alpha=.65
                self.lines[d.logicline1+li].setPen(pen)
        else:
            for li in np.arange(d.num_logic_inputs):
                self.lines[d.logicline1+li].setPen(None)
        
    def highres(self):
        d.togglehighres()
        
    def usb2(self):
        if self.ui.usb2Check.checkState() == QtCore.Qt.Checked:
            if not d.dousb and not d.enableusb2(): # no board data over USB2, so it stayed on serial readout
                self.ui.usb2Check.blockSignals(True)
                self.ui.usb2Check.setCheckState(QtCore.Qt.Unchecked)
                self.ui.usb2Check.blockSignals(False)
        else:
            if d.dousb:
                d.toggledousb()
        
    def grid(self):
        if self.ui.gridCheck.isChecked():
            self.ui.plot.showGrid(x=True, y=True)
        else:
            self.ui.plot.showGrid(x=False, y=False)
            
    def marker(self):
        if self.ui.markerCheck.isChecked():
            for li in range(self.nlines):
                self.lines[li].setSymbol("o")
                self.lines[li].setSymbolSize(3)
                #self.lines[li].setSymbolPen("black")
                self.lines[li].setSymbolPen(self.linepens[li].color())
                self.lines[li].setSymbolBrush(self.linepens[li].color())
        else:
            for li in range(self.nlines):
                self.lines[li].setSymbol(None)
                
    def resamp(self):
        if d.domt and self.ui.resampBox.value()>0:
            # (the -mt receiver processes write straight into the shared xydata, without resampling, and making a new
            # xydata here would leave them writing into the old one)
            print("sinc resampling doesn't work with -mt")
            with signalsblocked(self.ui.resampBox): self.ui.resampBox.setValue(0)
            return
        d.sincresample = self.ui.resampBox.value()
        if d.sincresample>0: d.xydata=np.empty([HaasoscopeLibQt.num_chan_per_board*HaasoscopeLibQt.num_board,2,d.sincresample*(d.num_samples-1)],dtype=float)
        else: d.xydata=np.empty([HaasoscopeLibQt.num_chan_per_board*HaasoscopeLibQt.num_board,2,1*(d.num_samples-1)],dtype=float)
        self.prepareforsamplechange()
    
    def dostartstop(self):        
        if d.paused:
            self.timer.start(0)
            self.timer2.start(1000)
            d.paused=False
            self.ui.runButton.setChecked(True)            
        else:
            self.timer.stop()
            self.timer2.stop()
            d.paused=True
            self.ui.runButton.setChecked(False)
    
    def prepareforsamplechange(self): #called when sampling is changed, to reset some things
        d.recordedchannel=[]
        #if d.doxyplot: plt.close(self.figxy)
        #if d.recorddata: plt.close(self.fig2d)
        
    def triggerlevelchanged(self,value):
        d.settriggerthresh(value)
        self.hline = (float(  value-128  )*d.yscale/256.)
        self.otherlines[1].setData( [d.min_x, d.max_x], [self.hline, self.hline] ) # horizontal line showing trigger threshold

    def triggerlevel2changed(self,value):
        d.settriggerthresh2(value)                
        self.hline2 =(float(  value-128  )*d.yscale/256.)
        self.otherlines[2].setVisible(True) # starts off being hidden, so now show it!
        self.otherlines[2].setData( [d.min_x, d.max_x], [self.hline2, self.hline2] )
        
    def thresh2(self):
        if self.ui.thresh2Check.checkState() == QtCore.Qt.Checked:
            self.ui.verticalSlider2.setEnabled(True)
            self.otherlines[2].setVisible(True)
        else:
            self.ui.verticalSlider2.setValue(0)
            self.ui.verticalSlider2.setEnabled(False)
            self.otherlines[2].setVisible(False)
    
    def triggerposchanged(self,value):
        if value>253 or value<3: return
        offset=5.0 # trig to readout delay
        scal = d.num_samples/256.
        point = value*scal + offset/pow(2,d.downsample)
        if d.downsample<0: point = 128*scal + (point-128*scal)*pow(2,d.downsample)
        d.settriggerpoint(int(point))
        self.vline = float(  2*(value-128)/256. *d.xscale /d.xscaling)
        self.otherlines[0].setData( [self.vline, self.vline], [d.min_y, d.max_y] ) # vertical line showing trigger time
    
    def rolling(self):
        d.rolltrigger = not d.rolltrigger
        d.tellrolltrig(d.rolltrigger)
        self.ui.rollingButton.setChecked(d.rolltrigger)
        if d.rolltrigger: self.ui.rollingButton.setText("Rolling/Auto")
        else: self.ui.rollingButton.setText("Normal")

    def single(self):
        d.getone = not d.getone
        self.ui.singleButton.setChecked(d.getone)
        
    def timefast(self):
        amount=1
        modifiers = app.keyboardModifiers()
        if modifiers == QtCore.Qt.ShiftModifier:
            amount*=5
        d.telldownsample(d.downsample-amount)
        self.timechanged()
    
    def timeslow(self):
        amount=1
        modifiers = app.keyboardModifiers()
        if modifiers == QtCore.Qt.ShiftModifier:
            amount*=5
        d.telldownsample(d.downsample+amount)
        self.timechanged()
    
    def timechanged(self):
        self.ui.plot.setRange(xRange=(d.min_x, d.max_x), yRange=(d.min_y, d.max_y)) 
        self.ui.plot.setMouseEnabled(x=False,y=False)
        self.ui.plot.setLabel('bottom', d.xlabel)
        self.ui.plot.setLabel('left', d.ylabel)
        self.triggerposchanged(self.ui.horizontalSlider.value())
        self.ui.timebaseBox.setText("downsample "+str(d.downsample))
        
    def risingfalling(self):
        d.fallingedge=not self.ui.risingedgeCheck.checkState()
        d.settriggertype(d.fallingedge)

    def decode(self):
        if self.ui.decodeCheck.checkState() == QtCore.Qt.Checked and not HaasoscopeLibQt.enable_ripyl:
            print("can't decode: ripyl isn't installed (get it from https://github.com/kevinpt/ripyl)")
            self.ui.decodeCheck.setCheckState(QtCore.Qt.Unchecked)
        if self.ui.decodeCheck.checkState() != QtCore.Qt.Checked:
            # delete all previous labels
            for label in self.decodelabels:
                self.ui.plot.removeItem(label)
            self.decodelabels = []

    def fft(self):
        if self.ui.fftCheck.checkState() == QtCore.Qt.Checked:
            d.fftchan = d.selectedchannel
            self.fftui = FFTWindow()
            self.fftui.setWindowTitle('HaasoscopeQt FFT of channel ' + str(d.fftchan))
            self.fftui.show()
            d.dofft = True
        else:
            if hasattr(self,"fftui"): self.fftui.close() # may be unchecked before ever opened
            d.dofft = False

    def persist(self):
        if self.ui.persistCheck.checkState() == QtCore.Qt.Checked:
            self.persistui = PersistWindow()
            self.persistui.setWindowTitle('HaasoscopeQt persist of channel ' + str(d.selectedchannel))
            self.persistui.show()
            d.recorddata=True; d.recorddatachan=d.selectedchannel; d.recordedchannel=[]
            self.firstpersist=True
            print("recorddata now",d.recorddata,"for channel",d.recorddatachan)
        else:
            d.recorddata=False; d.recorddatachan=d.selectedchannel; d.recordedchannel=[]
            print("recorddata now",d.recorddata)
            if hasattr(self,"persistui"): self.persistui.close() # may be unchecked before ever opened

    def drawing(self):
        if self.ui.drawingCheck.checkState() == QtCore.Qt.Checked:
            d.dodrawing=True
            print("drawing now",d.dodrawing)
        else:
            d.dodrawing=False
            print("drawing now",d.dodrawing)

    neventsinfile = 0 # events saved to the record file open now
    lastflush = 0. # when the record file was last flushed
    def record(self):
        if not self.savetofile: # start recording
            # A name that isn't taken (two files within a second got the same name, and the second replaced the
            # first), opened so that an existing file is never overwritten
            stem="Haasoscope_out_" + time.strftime("%Y%m%d-%H%M%S")
            ext=".h5" if self.doh5 else ".csv"
            fname=stem+ext; n=1
            while os.path.exists(fname): fname=stem+"_"+str(n)+ext; n+=1
            try:
                self.outf = h5py.File(fname,"w-") if self.doh5 else open(fname,"xt")
            except Exception as e:
                # don't flip savetofile until the file is actually open, or later
                # outf.close()/writes hit an undefined/half-open self.outf
                print("could not open record file",fname,":",e)
                self.ui.statusBar.showMessage("could not open record file: "+fname)
                return
            self.savetofile = True
            self.neventsinfile = 0
            self.lastflush = time.time()
            self.savedx = None # a new file starts with the times
            self.ui.statusBar.showMessage("now recording to file: "+fname)
            self.ui.actionRecord.setText("Stop recording")
        else: # stop recording
            self.savetofile = False
            if hasattr(self,"outf"): self.outf.close()
            self.ui.statusBar.showMessage("stopped recording to file")
            self.ui.actionRecord.setText("Record to file")
    
    def fastadclineclick(self, curve):
        for li in range(self.nlines):
            if curve is self.lines[li].curve:
                maxchan=li-HaasoscopeLibQt.num_chan_per_board*HaasoscopeLibQt.num_board
                if maxchan>=0: # these are the slow ADC channels
                    self.ui.slowchanBox.setValue(maxchan)
                    #print "selected slow curve", maxchan
                else:
                    self.ui.chanBox.setValue(li)
                    #print "selected curve", li
                    modifiers = app.keyboardModifiers()
                    if modifiers == QtCore.Qt.ShiftModifier:
                        self.ui.trigchanonCheck.toggle()
                    elif modifiers == QtCore.Qt.ControlModifier:
                        self.ui.chanonCheck.toggle()
    
    """ TODO:       
            elif event.key=="ctrl+r": 
                if self.ydatarefchan<0: self.ydatarefchan=self.selectedchannel
                else: self.ydatarefchan=-1
            elif event.key==">": self.refsinchan=self.selectedchannel; self.oldchanphase=-1.; self.reffreq=0;
            elif event.key=="Y": 
                if self.selectedchannel+1>=len(self.dooversample): print "can't do XY plot on last channel"
                else:
                    if self.dooversample[self.selectedchannel]==self.dooversample[self.selectedchannel+1]:
                        self.doxyplot=True; self.xychan=self.selectedchannel; print "doxyplot now",self.doxyplot,"for channel",self.xychan; return;
                    else: print "oversampling settings must match between channels for XY plotting"
    """
    
    linepens=[]
    def launch(self):        
        self.nlines = HaasoscopeLibQt.num_chan_per_board*HaasoscopeLibQt.num_board+len(HaasoscopeLibQt.max10adcchans)
        if self.db: print("nlines=",self.nlines)
        for li in np.arange(self.nlines):
            maxchan=li-HaasoscopeLibQt.num_chan_per_board*HaasoscopeLibQt.num_board
            c=(0,0,0)
            if maxchan>=0: # these are the slow ADC channels
                if HaasoscopeLibQt.num_board>1:
                    board = int(HaasoscopeLibQt.num_board-1-HaasoscopeLibQt.max10adcchans[maxchan][0])
                    if board % 4 == 0: c = (255 - 0.2 * 255 * maxchan, 0, 0)
                    if board % 4 == 1: c = (0, 255 - 0.2 * 255 * maxchan, 0)
                    if board % 4 == 2: c = (0, 0, 255 - 0.2 * 255 * maxchan)
                    if board % 4 == 3: c = (255 - 0.2 * 255 * maxchan, 0, 255 - 0.2 * 255 * maxchan)
                else:
                    c=(0.1*(maxchan+1),0.1*(maxchan+1),0.1*(maxchan+1))
                pen = pg.mkPen(color=c) # add linewidth=0.5, alpha=.5
                line = self.ui.plot.plot(pen=pen,name="slowadc_"+str(HaasoscopeLibQt.max10adcchans[maxchan]))
            else: # these are the fast ADC channels
                chan=li%4
                board=int(li/4)
                if self.db: print("chan =",chan,"and board =",board)
                if HaasoscopeLibQt.num_board>1:                    
                    if board%4==0: c=(255-0.2*255*chan,0,0)
                    if board%4==1: c=(0,255-0.2*255*chan,0)
                    if board%4==2: c=(0,0,255-0.2*255*chan)
                    if board%4==3: c=(255-0.2*255*chan,0,255-0.2*255*chan)
                else:
                    if chan==0: c="r"
                    if chan==1: c="g"
                    if chan==2: c="b"
                    if chan==3: c="m"
                pen = pg.mkPen(color=c) # add linewidth=1.0, alpha=.9
                line = self.ui.plot.plot(pen=pen,name=d.chtext+str(li))
            line.curve.setClickable(True)
            line.curve.sigClicked.connect(self.fastadclineclick)
            self.lines.append(line)
            self.linepens.append(pen)
        self.ui.chanBox.setMaximum(HaasoscopeLibQt.num_chan_per_board*HaasoscopeLibQt.num_board-1)
        self.ui.slowchanBox.setMinimum(0)
        self.ui.slowchanBox.setMaximum(max(len(HaasoscopeLibQt.max10adcchans)-1,0))
        #for the logic analyzer
        for li in np.arange(d.num_logic_inputs):
            line = self.ui.plot.plot(pen=None,name="logic_"+str(li)) # not drawn by default
            self.lines.append(line)
            if li==0: d.logicline1=len(self.lines)-1 # remember index where this first logic line is
        #other data to draw
        if d.fitline1>-1:
            pen = pg.mkPen(color="purple") # add linewidth=0.5, alpha=.5
            line = self.ui.plot.plot(pen=pen,name="fitline1") # not drawn by default
            line.setVisible(False)
            self.lines.append(line)
            d.fitline1=len(self.lines)-1 # remember index where this line is
        #trigger lines
        self.vline=0.0
        pen = pg.mkPen(color="k",width=1.0,style=QtCore.Qt.DashLine)
        line = self.ui.plot.plot([self.vline, self.vline], [-2.0, 2.0], pen=pen,name="trigger time vert")
        self.otherlines.append(line)
        self.hline = 0.0
        pen = pg.mkPen(color="k",width=1.0,style=QtCore.Qt.DashLine)
        line = self.ui.plot.plot( [-2.0, 2.0], [self.hline, self.hline], pen=pen,name="trigger thresh horiz")
        self.otherlines.append(line)
        self.hline2 = 0.0
        pen = pg.mkPen(color="b",width=1.0,style=QtCore.Qt.DashLine)
        line = self.ui.plot.plot( [-2.0, 2.0], [self.hline2, self.hline2], pen=pen,name="trigger thresh2 horiz") # not drawn by default
        line.setVisible(False)
        self.otherlines.append(line)
        #other stuff
        d.setxaxis()
        d.setyaxis()
        self.timechanged()
        self.ui.totBox.setMaximum(d.num_samples)
        self.ui.plot.showGrid(x=True, y=True)
        self.showboardstate() # init() set the calibrated offsets, highres, USB2 etc.

    def closeEvent(self, event):
        print("Handling closeEvent")
        self.timer.stop()
        self.timer2.stop()
        # Each step on its own, so one that fails (like a board that has gone away) can't skip the rest: a record file
        # left open is incomplete, and an FFT or persist window left open keeps the program running.
        steps = [self.outf.close] if self.savetofile else []
        steps += [getattr(self,w).close for w in ("fftui","persistui") if hasattr(self,w)]
        steps.append(d.cleanup)
        for step in steps:
            try: step()
            except Exception: traceback.print_exc()
        self.savetofile = False

    def stopacquisition(self):
        # Cleanly halt the acquisition timers (e.g. after a fatal serial/device error)
        # instead of sys.exit() from inside a Qt timer callback, which Qt swallows and
        # leaves the GUI in a zombie state.
        self.timer.stop()
        self.timer2.stop()
        d.paused=True
        d.timedout=True # so the rest of updateplot doesn't draw/save stale data
        self.ui.runButton.setChecked(False)
        self.ui.statusBar.showMessage("Acquisition stopped (see console for the error)")
        if self.exitonerror: self.quitwitherror()

    exitonerror = False # set by -exitonerror or -script: unattended runs quit with exit code 1 when acquisition fails
    def quitwitherror(self):
        # Quit with exit code 1, so a supervisor (like haasoscope_handler.py) sees the failure, power-cycles the board
        # and starts again, instead of waiting forever on a window with acquisition stopped.
        print("Quitting with exit code 1 after the error (-exitonerror or -script)")
        if self.savetofile:
            try: self.outf.close() # so the record file is complete
            except Exception: traceback.print_exc()
            self.savetofile = False
        try: d.cleanup()
        except Exception: traceback.print_exc()
        QtCore.QTimer.singleShot(0, lambda: QtWidgets.QApplication.exit(1)) # (queued, so it also works before app.exec_() runs)

    decodelabels = []
    firstpersist = True # default so the persist-draw path never reads it unset
    _busy = False # reentrancy guard, in case anything processes events mid-update (e.g. a script or a dialog)
    def updateplot(self):
        if self._busy: return # don't re-enter while we're mid-update
        self._busy = True
        try:
            self._updateplot()
        except Exception:
            traceback.print_exc()
            self.stopacquisition() # stop rather than let the timer storm-repeat the error
        finally:
            self._busy = False

    lastgoodevent = None # when the last event came in
    def _updateplot(self):
        self.mainloop()
        now = time.time()
        if self.lastgoodevent is None: self.lastgoodevent = now
        if d.timedout: # don't draw old junk if there was a timeout getting data (as often the case with no rolling trigger)
            waited = now-self.lastgoodevent
            if waited>2:
                if d.rollingtrigger: # (the rolling trigger triggers 5 times a second: the board isn't answering)
                    msg = "No event from the board for %d s: check the connection and the board's power"%waited
                    self.ui.statusBar.showMessage(msg)
                else: msg = "Waiting for a trigger (%d s)"%waited
                self.ui.plot.setTitle(msg)
            return
        if now-self.lastgoodevent>2 and d.rollingtrigger: self.ui.statusBar.clearMessage()
        self.lastgoodevent = now
        if self.savetofile: self.dosavetofile()
        if not self.ui.drawingCheck.checkState() == QtCore.Qt.Checked: return
        for li in range(self.nlines):
            maxchan=li-HaasoscopeLibQt.num_chan_per_board*HaasoscopeLibQt.num_board
            if maxchan>=0: # these are the slow ADC channels
                self.lines[li].setData(d.xydataslow[maxchan][0],d.xydataslow[maxchan][1])
            else:
                self.lines[li].setData(d.xydata[li][0],d.xydata[li][1])
        if d.dologicanalyzer:
            for li in np.arange(d.num_logic_inputs):
                self.lines[d.logicline1+li].setData(d.xydatalogic[li][0],d.xydatalogic[li][1])
        if d.dofft:
            self.fftui.fftline.setPen(self.linepens[d.fftchan])
            self.fftui.fftline.setData(d.fftfreqplot_xdata,d.fftfreqplot_ydata)
            self.fftui.ui.plot.setTitle("FFT plot of channel "+str(d.fftchan))
            self.fftui.ui.plot.setLabel('bottom', d.fftax_xlabel)
            self.fftui.ui.plot.setRange(xRange=(0.0, d.fftax_xlim))
            now = time.time()
            dt = now - self.fftui.fftlastTime
            if dt>3.0 or self.fftyrange<d.fftfreqplot_ydatamax*1.1:
                self.fftui.fftlastTime = now
                self.fftui.ui.plot.setRange(yRange=(0.0, d.fftfreqplot_ydatamax*1.1))
                self.fftyrange = d.fftfreqplot_ydatamax * 1.1
            if not self.fftui.isVisible(): # closed the fft window
                d.dofft = False
                self.ui.fftCheck.setCheckState(QtCore.Qt.Unchecked)
        if d.recorddata:
            if self.firstpersist:
                self.image1 = pg.ImageItem(image=d.recorded2d,opacity=0.5)
                self.persistui.ui.plot.addItem(self.image1)
                self.persistui.ui.plot.setTitle("Persist plot of channel "+str(d.recorddatachan))
                self.cmap = pg.colormap.get('CET-D8')
                try: self.bar = pg.ColorBarItem(interactive=False, colorMap=self.cmap) # pyqtgraph >=0.13
                except TypeError: self.bar = pg.ColorBarItem(interactive=False, cmap=self.cmap) # older pyqtgraph
                self.bar.setImageItem(self.image1) # (made once: making one per frame takes ~12 ms)
                self.firstpersist=False
            else:
                self.image1.setImage(image=d.recorded2d,opacity=0.5)
            self.image1.setRect(QtCore.QRectF(d.min_x,d.min_y,d.max_x-d.min_x,d.max_y-d.min_y))
            self.persistui.ui.plot.setLabel('bottom', d.xlabel)
            barmax = np.max(d.recorded2d) if d.recorded2d.size else 1 # np.max raises on an empty array
            self.bar.setLevels((0, barmax)) # (setImage above re-scaled the image's levels to its own range)
            if not self.persistui.isVisible(): # closed the fft window
                d.recorddata = False
                self.ui.persistCheck.setCheckState(QtCore.Qt.Unchecked)
        if self.ui.decodeCheck.checkState() == QtCore.Qt.Checked:
            # delete all previous labels
            for label in self.decodelabels:
                self.ui.plot.removeItem(label)
            self.decodelabels = [] # (they were kept, so every frame removed every label ever made again)
            if d.downsample>=0:
                resulttext,resultstart,resultend = d.decode()
                #print(resulttext,resultstart, d.min_x, d.max_x, d.xscale, d.xscaling)
                item=0
                while item<min(len(resulttext),len(resultstart)): # lists can differ on partial data
                    label = pg.TextItem(resulttext[item])
                    label.setColor(self.linepens[d.selectedchannel].color())
                    x=d.min_x+resultstart[item]*1e9/d.xscaling
                    label.setPos( QtCore.QPointF(x, -1) )
                    #print(x)
                    self.ui.plot.addItem(label)
                    self.decodelabels.append(label)
                    item=item+1
            else:
                print("can't decode when downsample is <0... go slower!")
        now = time.time()
        dt = now - self.lastTime + 0.00001
        self.lastTime = now
        if self.fps is None:
            self.fps = 1.0/dt
        else:
            s = np.clip(dt*3., 0, 1)
            self.fps = self.fps * (1-s) + (1.0/dt) * s
        self.ui.plot.setTitle('%0.2f fps' % self.fps)
        # (no app.processEvents() here: the 0 ms timer already goes back to the event loop after every frame, and
        # processing events in here, with _busy set, made the once-a-second drawtext timer return without doing anything)

    def sampleperiod(self,chan): # the time between the samples saved for a channel, in ns
        return 1000.0*d.sampleperiod_us(chan)

    savedx=None # the times (x data) last saved to the h5 file
    def dosavetofile(self):
        time_s=str(time.time())
        if self.doh5:
            datatosave=d.xydata[:,1,:] # save all y data by default
            xns=d.xydata[:,0,:]*d.xscaling # the times, in ns (the display's unit, ns/us/ms, depends on the zoom)
            if self.savedx is None or self.savedx.shape!=xns.shape or not np.allclose(self.savedx, xns, rtol=0, atol=1e-3): # (to 0.001 ns: converting from the display's unit rounds a little differently at each zoom)
                datatosave=np.stack([xns,d.xydata[:,1,:]],axis=1) # the times changed (timebase, oversampling, resampling...) or it's the file's first event: save them too
                self.savedx=xns
            h5ds = self.outf.create_dataset(str(self.nevents), data=datatosave, dtype='float32', compression="lzf") #compression="gzip", compression_opts=5)
            #about 3kB per event per board (4 channels) for 512 samples
            h5ds.attrs['time']=time_s
            h5ds.attrs['trigger_position']=str(self.vline*d.xscaling) # ns
            h5ds.attrs['sample_period'] =str(self.sampleperiod(0)) # ns (channel 0's: see sample_periods for each channel)
            h5ds.attrs['sample_periods'] =np.array([self.sampleperiod(c) for c in range(len(d.xydata))]) # ns between saved samples, for each channel
            h5ds.attrs['num_samples'] =str(d.num_samples)
            if d.dologicanalyzer: h5ds = self.outf.create_dataset(str(self.nevents)+"_logic", data=d.xydatalogicraw, dtype='uint8', compression="lzf")
            # see h5py_analyze_example.py for how to read in python
        else:
            for c in range(HaasoscopeLibQt.num_chan_per_board*HaasoscopeLibQt.num_board):
                if self.lines[c].isVisible(): # only save the data for visible channels
                    self.outf.write(str(self.nevents)+",") # start of each line is the event number
                    self.outf.write(time_s+",") # next column is the time in seconds of the current event
                    self.outf.write(str(c)+",") # next column is the channel number
                    self.outf.write(str(self.vline*d.xscaling)+",") # next column is the trigger time
                    self.outf.write(str(self.sampleperiod(c))+",") # next column is the time between samples, in ns
                    self.outf.write(str(d.num_samples)+",") # next column is the number of samples
                    d.xydata[c][1].tofile(self.outf,",",format="%.3f") # save y data (1) from fast adc channel c
                    self.outf.write("\n") # newline
            if d.dologicanalyzer: # the 8 logic analyzer bits of each board's samples, as numbers 0-255
                for b in range(HaasoscopeLibQt.num_board):
                    self.outf.write(str(self.nevents)+","+time_s+",") # the same first columns as the channels' lines,
                    self.outf.write(str(-1-b)+",") # with channel -1-board (-1 for board 0, -2 for board 1, ...)
                    self.outf.write(str(self.vline*d.xscaling)+",")
                    self.outf.write(str(1000.0*pow(2,max(d.downsample,0))/d.clkrate)+",") # (the board's own sample period, in ns)
                    self.outf.write(str(d.num_samples)+",")
                    d.xydatalogicraw[b].tofile(self.outf,",")
                    self.outf.write("\n")  # newline
        self.neventsinfile += 1
        if time.time()-self.lastflush>1.0: # so what's recorded so far is readable even if the program dies
            self.lastflush = time.time()
            try: self.outf.flush()
            except Exception: traceback.print_exc()
    
    nevents=0
    oldnevents=0
    tinterval=100.
    oldtime=time.time()
    def mainloop(self):
        if d.paused: time.sleep(.1)
        else:
            try: status=d.getchannels()
            except SerialException:
                print("Serial exception getting channels!!")
                self.stopacquisition(); return
            except HaasoscopeLibQt.DeviceError: # qualified - DeviceError isn't a global in this module
                print("Device error")
                self.stopacquisition(); return
            if status==2: self.selectchannel() #we updated the switch data
            if d.db: print(time.time()-d.oldtime,"done with evt",self.nevents)
            self.nevents += 1
            if self.nevents-self.oldnevents >= self.tinterval:
                now=time.time()
                elapsedtime=now-self.oldtime
                self.oldtime=now
                lastrate = round(self.tinterval/elapsedtime,2)
                if d.dologicanalyzer: nchan = HaasoscopeLibQt.num_chan_per_board + 1
                else: nchan = HaasoscopeLibQt.num_chan_per_board
                badmsg = " ("+str(d.nbadevents)+" bad)" if d.nbadevents>0 else ""
                if d.nretries>0: badmsg += " ("+str(d.nretries)+" re-requested)"
                print(self.nevents,"events,",lastrate,"Hz",round(lastrate*HaasoscopeLibQt.num_board*d.num_samples*nchan/1e6,3),"MB/s"+badmsg)
                d.nbadevents = 0 # reset the bad-event counter for the next interval
                d.nretries = 0
                if lastrate>40: self.tinterval=500.
                else: self.tinterval=100.
                self.oldnevents=self.nevents
                newrecordedchannellength=int(max(10,5*lastrate)) #the number of events to show on the persist plot
                if newrecordedchannellength<len(d.recordedchannel):
                    del d.recordedchannel[0:len(d.recordedchannel)-newrecordedchannellength]
                d.recordedchannellength=newrecordedchannellength
            if self.savetofile and self.neventsinfile>=self.numrecordeventsperfile: # close it and open a new file
                self.record()
                self.record()
            if d.getone and not d.timedout: self.dostartstop()

    def drawtext(self): # happens once per second
        if self._busy: return # don't run while updateplot is talking to the same serial port
        self._busy = True
        try:
            d.tellrolltrig(d.rolltrigger) #because sometimes the message had been lost
            self.ui.textBrowser.setText(d.chantext())
            self.ui.textBrowser.append("trigger threshold: " + str(round(self.hline,3)))
        except Exception:
            traceback.print_exc() # a hiccup here shouldn't kill the once-a-second timer
        finally:
            self._busy = False

if __name__ == '__main__':
    import libs.HaasoscopeLibQt as HaasoscopeLibQt

    print('Argument List:', str(sys.argv))
    for a in sys.argv:
        if a[0] == "-":
            #print(a)
            if a[1:3] == "sr": #eg: -sr4
                slowadc_ram_width = int(a[3:])
                if slowadc_ram_width > HaasoscopeLibQt.max_slowadc_ram_width:
                    print("slowadc_ram_width", slowadc_ram_width, "too large")
                elif slowadc_ram_width < 1:
                    print("slowadc_ram_width", slowadc_ram_width, "too small")
                else:
                    HaasoscopeLibQt.slowadc_ram_width = slowadc_ram_width
                    print("slowadc_ram_width set to", HaasoscopeLibQt.slowadc_ram_width)
            elif a[1:4] == "adc": #eg: -adc[(0,110),(0,118)]
                exec("HaasoscopeLibQt.max10adcchans=" + a[4:])
                print("max10adcchans set to", HaasoscopeLibQt.max10adcchans)
            elif a[1] == "r": #eg: -r12
                ram_width = int(a[2:])
                if ram_width > HaasoscopeLibQt.max_ram_width:
                    print("ram_width", ram_width, "is bigger than the max allowed", HaasoscopeLibQt.max_ram_width)
                    HaasoscopeLibQt.ram_width = HaasoscopeLibQt.max_ram_width
                elif ram_width < 1:
                    print("ram_width", ram_width, "is less than 1")
                    HaasoscopeLibQt.ram_width = 1
                else:
                    HaasoscopeLibQt.ram_width = ram_width
                print("ram_width set to", HaasoscopeLibQt.ram_width)
            elif a[1] == "b": #eg: -b2
                HaasoscopeLibQt.num_board = int(a[2:])
                print("num_board set to", HaasoscopeLibQt.num_board)

    d = HaasoscopeLibQt.Haasoscope()

    script=""
    for a in sys.argv:
        if a[0] == "-":
            #print(a)
            if a[1:3] == "mt":
                d.domt=True
                print("domt set to",d.domt)
            elif a[1:8] == "fastusb": # (no longer needed: fast USB2 is used whenever a hat can do it)
                print("-fastusb: fast USB2 is now used whenever the USB2 hat can do it")
            elif a[1:7] == "script": #eg: -scriptmysetup.py will run those commands after setup
                script = str(a[7:])
                print("script set to", script)
                MainWindow.exitonerror = True # a scripted run is unattended: quit with an error code if acquisition fails
            elif a[1:] == "exitonerror":
                MainWindow.exitonerror = True
                print("will quit with exit code 1 if acquisition fails")
            elif a[1] == "s" and a[2]!="r":
                d.serialdelaytimerwait = int(a[2:])
                d.adaptiveserialdelay = False # set by hand: keep it
                print("serialdelaytimerwait set to", d.serialdelaytimerwait)
            elif a[1] == "p":
                d.serport = a[2:]
                print("serial port manually set to", d.serport)
            elif a[1] == "t": # (-t<port> and -tauto were for the trigger board, which is no longer supported)
                print(a, "ignored: the trigger board is no longer supported")

    # (-mt needs fast USB2, which is only known once the hat is found: init ignores it otherwise)

    print("Python version", sys.version)
    app = QtWidgets.QApplication.instance()
    standalone = app is None
    if standalone:
        #print('INSIDE STANDALONE')
        app = QtWidgets.QApplication(sys.argv)

    try:
        font = app.font();
        font.setPixelSize(11);
        app.setFont(font);
        win = MainWindow()
        win.setWindowTitle('Haasoscope Qt')
        def excepthook(etype, value, tb):
            # An exception in a Qt handler (a control, a timer) otherwise aborts the program (PyQt5 5.5+) without its
            # cleanup, and a record file that isn't closed may not be readable: print it, show it, and carry on.
            if issubclass(etype, KeyboardInterrupt): app.quit(); return
            traceback.print_exception(etype, value, tb)
            try: win.ui.statusBar.showMessage("Error: "+str(value)+" (see the console)")
            except Exception: pass
        sys.excepthook = excepthook
        if not d.setup_connections():
            print("Exiting now - failed setup_connections!")
            sys.exit(1)
        if not d.init():
            print("Exiting now - failed init!")
            d.cleanup()
            sys.exit(1)
        win.launch()
        win.triggerposchanged(128)  # center the trigger

        if script != "":
            print("Excecuting file", script)
            exec(open(script).read())
            win.showboardstate() # the script may have changed settings in the library directly

        win.dostartstop()
    except SerialException:
        print("serial com failed! - exiting")
        try: d.cleanup()
        except Exception: pass
        sys.exit(1) # rather than leave a half set-up window open

    if standalone:
        rv=app.exec_()
        sys.exit(rv)
    else:
        print("Done, but Qt window still active")
