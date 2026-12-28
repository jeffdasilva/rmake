/^# Files$/ { files=1 }
files && /^all::([ \t]|$)/ { active=1; print; next }
active && /^#  (Last modified |Modification time never checked\.|File does not exist\.|File has (not )?been updated\.)/ { print }
active && /^$/ { active=0 }
