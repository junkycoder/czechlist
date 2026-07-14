# Zadání / Brief — Living Checklist Loop (LCL)

> **Originál (kanonický): tento soubor je česky.** Překlady jsou v
> [`lang/`](./lang) a jen odkazují sem. Když se něco rozchází, platí čeština.
>
> Překlady: [English](./lang/en.md) · [Deutsch](./lang/de.md) ·
> [Español](./lang/es.md) · [Français](./lang/fr.md) · [Italiano](./lang/it.md) ·
> [Polski](./lang/pl.md) · [Русский](./lang/ru.md) · [中文](./lang/zh.md)

**Cíl:** řídit vývoj softwaru i návrh hardwaru pomocí jediného rostoucího
markdownového souboru, který je zároveň pamětí projektu i jeho kontraktem — „co
musí platit o výsledku".

**Jak to funguje:** Soubor je rozdělen na sekce (moduly) s popisem pro lidi i
agenty. Pod nimi jsou položky — požadavky, které výsledek musí splnit. Agenti i
lidé na souboru pracují ve smyčce. Každé kolo jeden agent: (1) zkontroluje práci
předchůdce, (2) vezme první nehotový úkol se splněnými závislostmi, (3) splní ho
a doloží důkazem, (4) zapíše, co zjistil, pro dalšího.

**Pravidla:** Hotový úkol musí mít důkaz; bez něj je neplatný. Nikdo nesmí
naohýbat vadné zadání do falešného splnění — místo toho položí otázku nebo vznese
spor. Ověřené samozřejmosti se povyšují do popisu sekce a už se neověřují.

**Tři údržbové role:** rozbíječ rozbije moc velký úkol na menší; čistič slučuje
duplicity a sbaluje hotové podstromy; řadič přerovnává pořadí podle priority.
Smyčka se ukončí, jakmile přestane dávat smysl (fail fast).

**Deník:** vedle strojového logu má soubor jeden lidský deník na konci, kam píšou
všichni (lidé i agenti), jeden řádek na poznámku ve formátu `Autor: text`.

**Identita a jazyk:** jazyk dokumentu je hlavní metadatum (`lang:`) a může to být
i vlastní varianta (dialekt, osobní styl) — dokument nese identitu svých lidských
tvůrců.

LCL je kontraktní vrstva nad repem (GitHub/Gitea), ne náhrada issue trackeru.
