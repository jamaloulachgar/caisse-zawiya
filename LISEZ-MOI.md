# Caisse de la zaouïa – version Netlify

Fichiers :
- index.html              → l'application (HTML / CSS / JavaScript)
- netlify/functions/api.mjs → le petit serveur (lecture publique, écriture avec mot de passe)
- netlify.toml, package.json → configuration Netlify
- logo.png

## Mettre en ligne (GitHub + Netlify)
1. Mets TOUS ces fichiers dans ton dépôt GitHub (en gardant le dossier netlify/functions).
2. Sur https://app.netlify.com → Add new project → Import an existing project → GitHub → choisis le dépôt.
3. Laisse les réglages par défaut (Build command vide, Publish directory = .) → Deploy.
4. Site configuration → Environment variables → Add a variable :
      Key   : ADMIN_PASSWORD
      Value : ton mot de passe (ex. Jamal2026)
5. Deploys → Trigger deploy → Deploy site (pour prendre en compte le mot de passe).
6. Ouvre ton lien https://xxxx.netlify.app → bouton « دخول الأمين » → mot de passe.

Les données sont enregistrées dans Netlify Blobs : elles ne se perdent pas.
Fais quand même une sauvegarde de temps en temps : الإعدادات → تحميل نسخة (JSON).
