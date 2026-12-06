ifdef TOKEN
PHYSICAL_RESULT := present
else
PHYSICAL_RESULT := hidden
endif
$(eval $(value DECIDE))
