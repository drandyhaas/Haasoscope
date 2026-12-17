# Makes pyframes.hex and pyframes.vh for tb_flash.v: 162 frames built by the software (libs/firmwareupdate.py frame()),
# so the simulation checks that the software and the firmware's decoder agree on the frame layout and its check sum.
import os, sys
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, '..', '..', '..', 'software'))
from libs import firmwareupdate as fu
pairs = [(8250, 0x89abcdef), (8251, 0x00000000), (29184, 0xfedcba98), (44031, 0x12345678), (5, 0xa5a55a5a)]
bs = b''.join(fu.frame(a, w) for a, w in pairs)
open(os.path.join(here, 'pyframes.hex'), 'w').write('\n'.join('%02x' % b for b in bs) + '\n')
open(os.path.join(here, 'pyframes.vh'), 'w').write('localparam NPY = %d;\n' % len(pairs) + ''.join(
    "initial begin pyaddr[%d] = %d; pyword[%d] = 32'h%08x; end\n" % (i, a, i, w) for i, (a, w) in enumerate(pairs)))
