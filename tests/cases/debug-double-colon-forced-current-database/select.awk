/^all::([ \t]|$)/ { current = 1; print; next }
current && /^#  File is secondary / { print "secondary=yes"; marked=1 }
current && /^$/ { if (!marked) print "secondary=no"; current=marked=0 }
