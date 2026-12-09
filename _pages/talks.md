---
layout: page
permalink: /talks/
title: talks
description: talks and posters at conferences, workshops, schools and seminars.
nav: true
nav_order: 2
---

<p class="text-right"><a href="{{ '/pt/palestras/' | relative_url }}">🇧🇷 Versão em português</a></p>

### Recorded talks

{% include talk_videos.liquid lang="en" %}

### All talks and posters

{% assign talks_by_year = site.data.talks | group_by: "year" %}

<div class="talks">
{%- for group in talks_by_year -%}
<h2 class="year">{{ group.name }}</h2>
<ul>
{%- for t in group.items -%}
<li class="mb-2"><strong>{{ t.title }}</strong>{% if t.event %}<br>{{ t.event }}{% endif %}{% if t.location %} · {{ t.location }}{% endif %}{% if t.type %} · <em>{{ t.type }}</em>{% endif %}{% if t.slides %} · <a href="{{ t.slides }}" target="_blank" rel="noopener noreferrer">slides</a>{% endif %}{% if t.video %} · <a href="https://www.youtube.com/watch?v={{ t.video }}{% if t.video_start %}&t={{ t.video_start }}s{% endif %}" target="_blank" rel="noopener noreferrer"><i class="fa-brands fa-youtube"></i> video</a>{% endif %}{% if t.award %}<br><i class="fa-solid fa-trophy"></i> {{ t.award }}{% endif %}</li>
{%- endfor -%}
</ul>
{%- endfor -%}
</div>
