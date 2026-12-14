ifdef TOKEN
$(info condition=token)
else
$(info condition=hidden)
endif
ifdef LOCAL
$(info condition=local)
endif
ifdef VISIBLE
$(info condition=visible)
endif
