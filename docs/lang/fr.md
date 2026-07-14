# Brief — Living Checklist Loop (LCL)

> Traduction. Original canonique (tchèque) : [`../BRIEF.md`](../BRIEF.md).

**Objectif :** piloter à la fois le développement logiciel et la conception
matérielle à l'aide d'un unique fichier Markdown évolutif qui est à la fois la
mémoire du projet et son contrat — « ce que le résultat doit satisfaire ».

**Fonctionnement :** Le fichier est divisé en sections (modules), chacune avec une
description pour les humains et les agents. En dessous se trouvent des éléments —
des exigences que le résultat doit remplir. Agents et humains travaillent sur le
fichier en boucle. À chaque tour, un agent : (1) contrôle le travail du précédent,
(2) prend la première tâche inachevée dont les dépendances sont satisfaites, (3)
l'accomplit et y joint une preuve, (4) note ce qu'il a appris pour le suivant.

**Règles :** Une tâche terminée doit avoir une preuve ; sans elle, elle est
invalide. Personne ne peut tordre un cahier des charges défectueux en une fausse
réalisation — il pose plutôt une question ou soulève un différend. Les certitudes
vérifiées sont promues dans la description de la section et ne sont plus
revérifiées.

**Trois rôles de maintenance :** le casseur découpe une tâche trop grande en plus
petites ; le nettoyeur fusionne les doublons et replie les sous-arbres terminés ;
le trieur réordonne les éléments par priorité. La boucle s'arrête dès que
continuer n'a plus de sens (fail fast).

**Journal :** à côté du log machine, le fichier a un journal humain à la fin,
écrit par tous (humains et agents), une note par ligne sous la forme
`Auteur : texte`.

**Identité et langue :** la langue du document est une métadonnée principale
(`lang:`) et peut même être une variante propre (dialecte, style personnel) — le
document porte l'identité de ses créateurs humains.

LCL est une couche contractuelle au-dessus du dépôt (GitHub/Gitea), et non un
remplacement de gestionnaire de tickets.
