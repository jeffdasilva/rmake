ifdef TOKEN
$(info condition=token)
else
$(info condition=hidden)
endif
ifdef LOCAL
$(info condition=local)
endif
ifndef ABSENT
$(info condition=absent)
endif
ifdef VISIBLE
$(info condition=visible)
endif
