package FlushHarness;
# Flush each complete runner log before an SSH helper writes to the same descriptor.
use strict;
use warnings;
use IO::Handle;
STDOUT->autoflush(1);
1;
