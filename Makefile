.PHONY: test image
test:
	python -m unittest discover -v

image:
	docker build -t email-api:0.2.0 .
