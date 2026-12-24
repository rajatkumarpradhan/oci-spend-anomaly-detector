.PHONY: test report fmt tf-init tf-test check

test:
	python3 -m unittest discover -s tests -t . -v

report:
	python3 -m costanom.cli samples/daily_cost.csv --fail-on high

clean:
	python3 -m costanom.cli samples/daily_cost_clean.csv --fail-on high

fmt:
	cd terraform && terraform fmt -check -recursive .

tf-init:
	cd terraform && terraform init -backend=false -input=false

tf-test: tf-init
	cd terraform && terraform test

check: test report clean tf-test
