# Brief — Living Checklist Loop (LCL)

> Traducción. Original canónico (checo): [`../BRIEF.md`](../BRIEF.md).

**Objetivo:** dirigir tanto el desarrollo de software como el diseño de hardware
con un único archivo Markdown en crecimiento que es a la vez la memoria del
proyecto y su contrato: «lo que el resultado debe cumplir».

**Cómo funciona:** El archivo se divide en secciones (módulos), cada una con una
descripción para humanos y agentes. Debajo hay elementos: requisitos que el
resultado debe cumplir. Agentes y humanos trabajan en el archivo en un bucle. En
cada ronda, un agente: (1) audita el trabajo del anterior, (2) toma la primera
tarea sin terminar cuyas dependencias estén cumplidas, (3) la completa y adjunta
una prueba, (4) anota lo que aprendió para el siguiente.

**Reglas:** Una tarea terminada debe tener prueba; sin ella, no es válida. Nadie
puede forzar un encargo defectuoso hasta una finalización falsa; en su lugar
plantea una pregunta o presenta una objeción. Las certezas verificadas se
promueven a la descripción de la sección y ya no se vuelven a comprobar.

**Tres roles de mantenimiento:** el rompedor divide una tarea demasiado grande en
otras más pequeñas; el limpiador fusiona duplicados y pliega los subárboles
terminados; el ordenador reordena los elementos por prioridad. El bucle se detiene
en cuanto continuar deja de tener sentido (fail fast).

**Diario:** junto al registro de máquina, el archivo tiene un diario humano al
final, escrito por todos (humanos y agentes), una nota por línea como
`Autor: texto`.

**Identidad e idioma:** el idioma del documento es un metadato principal (`lang:`)
y puede ser incluso una variante propia (dialecto, estilo personal): el documento
lleva la identidad de sus creadores humanos.

LCL es una capa de contrato por encima del repositorio (GitHub/Gitea), no un
sustituto de un gestor de incidencias.
