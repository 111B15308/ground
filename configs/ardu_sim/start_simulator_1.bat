@echo off
cd copter1
start arducopter -w -S --model + --speedup 1 --defaults parameters/copter.parm -I0 --home 22.9049399147239,120.272397994995,15.48,0 
::cd ../copter2
::start arducopter -w -S --model + --speedup 1 --defaults parameters/copter.parm -I1 --home 22.9049399147239,120.272545084364,17.48,0
::cd ../copter3
::start arducopter -w -S --model + --speedup 1 --defaults parameters/copter.parm -I2 --home 22.9049399147239,120.272250905626,13.48,0
::cd ../copter4
::start arducopter -w -S --model + --speedup 1 --defaults parameters/copter.parm -I3 --home 22.9049399147239,120.272692173733,19.48,0
::cd ../copter5
::start arducopter -w -S --model + --speedup 1 --defaults parameters/copter.parm -I4 --home 22.9049399147239,120.272103816257,11.48,0


::start arducopter -w -S --model + --speedup 1 --defaults parameters/copter.parm -I1
::start arducopter -w -S --model + --speedup 1 --defaults parameters/copter.parm -I2
::start arducopter -w -S --model + --speedup 1 --defaults parameters/copter.parm -I3