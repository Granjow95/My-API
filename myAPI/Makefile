SHELL := /bin/bash
.PHONY: encode

# Usage : make encode 480 /public/videos/1/video.mp4

encode:
	@args="$(filter-out $@,$(MAKECMDGOALS))"; \
	format="$$(echo $$args | awk '{print $$1}')"; \
	file="$$(echo $$args | awk '{print $$2}')"; \
	if [ -z "$$format" ] || [ -z "$$file" ]; then \
		echo "Usage : make encode <format> </public/.../video.mp4>"; \
		echo "   ex : make encode 480 /public/videos/1/video.mp4"; \
		exit 1; \
	fi; \
	src_clean="$${file#/}"; \
	dir="$${src_clean%/*}"; \
	base="$${src_clean##*/}"; \
	name="$${base%.*}"; \
	ext="$${base##*.}"; \
	out="$${dir}/$${name}_$${format}.$${ext}"; \
	echo "🎬 Encoding $$src_clean → $$out"; \
	ffmpeg -y -i "$$src_clean" -vf "scale=-2:$$format" \
		-c:v libx264 -preset veryfast -crf 23 -movflags +faststart \
		-c:a aac -b:a 128k "$$out" && \
	echo "Done : /$$out"

%:
	@:
