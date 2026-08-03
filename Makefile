ANSIBLE_CONFIG := $(CURDIR)/ansible.cfg
export ANSIBLE_CONFIG

.PHONY: check-public ansible-syntax template-test tofu-fmt tofu-fmt-check

check-public:
	./scripts/check-public-safety

ansible-syntax:
	ansible-playbook --syntax-check playbooks/site.yml

template-test:
	ansible-playbook -i localhost, tests/render-templates.yml

tofu-fmt:
	tofu fmt -recursive tofu

tofu-fmt-check:
	tofu fmt -check -recursive tofu
