# Notifications par e-mail : document de conception

*Date : 02/01/2027. Demande d'Imelda (point 6 de sa liste) : le manager est prévenu d'une nouvelle demande, le salarié est prévenu de la décision.*

## 1. Fonctionnement
- **Nouvelle demande** (un salarié envoie une demande) : un e-mail part vers **chaque manager actif** de l'entreprise, lien vers la page « Demandes à traiter ».
- **Décision** (un manager accepte ou refuse) : un e-mail part vers **le salarié**, lien vers sa page « Mes demandes ».
- **Choix de chacun** : dans « Mon compte », une case « Recevoir les notifications par e-mail », **cochée par défaut**. Un compte qui la décoche ne reçoit plus ces e-mails (les invitations et les liens de mot de passe oublié partent toujours).
- Seuls les comptes **actifs et activés** (mot de passe choisi) reçoivent des notifications.

## 2. Contenu des e-mails
Comme pour les invitations, **aucun texte saisi par quelqu'un** (nom, motif, commentaire, nom d'un type de congé, nom de l'entreprise) : le site ne peut pas servir à envoyer un message choisi par un inconnu. Un e-mail contient seulement des dates, un nombre de jours, le statut et le lien :

- « Nouvelle demande de congé à traiter » : « Une demande d'absence du 12/01/2027 au 14/01/2027 (3 jours) attend votre décision : {lien} »
- « Votre demande de congé est acceptée » / « … est refusée » : « Votre demande d'absence du 12/01/2027 au 14/01/2027 (3 jours) a été acceptée. Détails : {lien} »

Les demi-journées apparaissent comme dans l'appli (« 12/01/2027 après-midi », « 2,5 jours »). Pour un seul jour : « le 12/01/2027 » (avec « matin » ou « après-midi » pour une demi-journée).

## 3. Règles d'envoi
- **Une notification qui échoue ne bloque jamais l'action** : la demande est enregistrée, la décision aussi ; l'échec est écrit dans le journal du serveur (avec le diagnostic clair existant). Pas de message d'erreur à l'utilisateur, pas de nouvel essai.
- **Limites** : nouvelle catégorie `notification`, avec son propre quota par entreprise (60 par heure, `MAIL_LIMITE_NOTIFICATION_HEURE`, à part de celui des administrateurs ; modifié après la revue) et comptée dans le plafond du site (450 par 24 h). La limite par destinataire est plus large pour les notifications : **20 par heure** (`MAIL_LIMITE_NOTIFICATION_DESTINATAIRE`), un manager pouvant recevoir beaucoup de demandes. Notification bloquée par une limite : ignorée et notée dans le journal.
- Les e-mails partent pendant la requête (quelques secondes avec Gmail s'il y a plusieurs managers) : accepté pour ce projet.

## 4. Décisions de Claude (modifiables)
- Tous les managers de l'entreprise sont prévenus (l'appli n'a pas d'équipes).
- Pas de notification pour l'annulation d'une demande par le salarié.
- Case de désabonnement dans « Mon compte », cochée par défaut.
