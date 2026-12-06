ifdef TOKEN
PHYSICAL := present
else
PHYSICAL := hidden
endif
$(eval $(value CHOOSE))
