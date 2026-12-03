from flask_sqlalchemy import SQLAlchemy
from decimal import Decimal, ROUND_HALF_UP
from enum import Enum
from datetime import datetime, date
from flask_login import UserMixin
import json

db = SQLAlchemy()


class StatutPaiement(Enum):
    PAYE = "Payé"
    PARTIEL = "Partiel"
    IMPAYE = "Impayé"


class StatutLocataire(Enum):
    ACTIF = "Actif"
    INACTIF = "Inactif"


class TypeEtatLieux(Enum):
    ENTREE = "Entrée"
    SORTIE = "Sortie"


# --- NOUVEAU : La table qui gère tes comptes ---
class User(db.Model, UserMixin):
    __tablename__ = 'user'
    id = db.Column(db.Integer, primary_key=True)
    pseudo = db.Column(db.String(100), unique=True, nullable=False)
    email = db.Column(db.String(200), unique=True, nullable=False, index=True)
    password = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    nom_proprietaire = db.Column(db.String(100), nullable=True)
    prenom_proprietaire = db.Column(db.String(100), nullable=True)
    adresse_proprietaire = db.Column(db.String(300), nullable=True)
    code_postal_proprietaire = db.Column(db.String(10), nullable=True)
    ville_proprietaire = db.Column(db.String(100), nullable=True)

    # Un utilisateur possède plusieurs SCI, configs et programmations
    scis = db.relationship('SCI', backref='owner', lazy=True, cascade='all, delete-orphan')
    configs_email = db.relationship('ConfigEmail', backref='owner', lazy=True, cascade='all, delete-orphan')
    programmations = db.relationship('ProgrammationAppel', backref='owner', lazy=True, cascade='all, delete-orphan')
    biens_directs = db.relationship('BienImmobilier', foreign_keys='BienImmobilier.user_id', backref='direct_owner', lazy=True, cascade='all, delete-orphan')


# --- Table de vérification d'email & réinitialisation de mot de passe ---
class EmailVerification(db.Model):
    __tablename__ = 'email_verification'
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(200), index=True, nullable=False)
    code = db.Column(db.String(6), nullable=False)
    token = db.Column(db.String(100), unique=True, index=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=True)
    purpose = db.Column(db.String(30), nullable=False, default='register')  # 'register' ou 'reset_password'
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    expires_at = db.Column(db.DateTime, nullable=False)
    is_used = db.Column(db.Boolean, default=False)
    attempts = db.Column(db.Integer, default=0)


class SCI(db.Model):
    __tablename__ = 'sci'

    id = db.Column(db.Integer, primary_key=True)
    # --- MODIFICATION : On lie la SCI à l'utilisateur ---
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)

    nom = db.Column(db.String(200), nullable=False)
    type_sci = db.Column(db.String(20), nullable=False, default='Immeuble')
    ville = db.Column(db.String(100), nullable=False)
    siret = db.Column(db.String(14), nullable=True)
    adresse = db.Column(db.String(300), nullable=True)
    code_postal = db.Column(db.String(10), nullable=True)
    email = db.Column(db.String(200), nullable=True)

    biens = db.relationship('BienImmobilier', backref='sci', lazy=True, cascade='all, delete-orphan')

    @property
    def adresse_complete(self):
        parts = []
        if self.adresse:
            parts.append(self.adresse)
        if self.code_postal:
            parts.append(self.code_postal)
        if self.ville:
            parts.append(self.ville)
        return ', '.join(parts) if parts else ''

    @property
    def total_attendu(self):
        total = Decimal('0.00')
        for bien in self.biens:
            total += bien.total_attendu
        return total

    @property
    def total_encaisse(self):
        total = Decimal('0.00')
        for bien in self.biens:
            total += bien.total_encaisse
        return total

    @property
    def reste_a_percevoir(self):
        return self.total_attendu - self.total_encaisse

    @property
    def taux_encaissement(self):
        attendu = self.total_attendu
        if attendu == 0:
            return Decimal('100.00')
        return ((self.total_encaisse / attendu) * 100).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


class BienImmobilier(db.Model):
    __tablename__ = 'bien_immobilier'

    id = db.Column(db.Integer, primary_key=True)
    adresse = db.Column(db.String(300), nullable=False)
    code_postal = db.Column(db.String(10), nullable=True)
    ville = db.Column(db.String(100), nullable=True)
    type_bien = db.Column(db.String(50), nullable=False)
    charges_json = db.Column(db.Text, nullable=True)
    sci_id = db.Column(db.Integer, db.ForeignKey('sci.id'), nullable=True, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True, index=True)

    appartements = db.relationship('Appartement', backref='bien', lazy=True, cascade='all, delete-orphan')

    @property
    def charges_liste(self):
        if not self.charges_json:
            return []
        try:
            data = json.loads(self.charges_json)
            if not isinstance(data, list):
                return []
            cleaned = []
            for item in data:
                if not isinstance(item, dict):
                    continue
                libelle = str(item.get('libelle') or '').strip()
                montant_raw = item.get('montant')
                try:
                    montant_decimal = Decimal(str(montant_raw)).quantize(Decimal('0.01'))
                except Exception:
                    montant_decimal = Decimal('0.00')
                if libelle and montant_decimal >= 0:
                    cleaned.append({'libelle': libelle, 'montant': str(montant_decimal)})
            return cleaned
        except Exception:
            return []

    @property
    def total_charges_configurees(self):
        total = Decimal('0.00')
        for item in self.charges_liste:
            total += Decimal(str(item.get('montant', 0)))
        return total

    @property
    def total_attendu(self):
        total = Decimal('0.00')
        for appart in self.appartements:
            if appart.locataire_actif:
                total += Decimal(str(appart.loyer_mensuel or 0)) + Decimal(str(appart.charges or 0))
        return total

    @property
    def total_encaisse(self):
        total = Decimal('0.00')
        for appart in self.appartements:
            if appart.locataire_actif:
                for paiement in appart.locataire_actif.paiements:
                    if paiement.mois == date.today().month and paiement.annee == date.today().year:
                        total += Decimal(str(paiement.montant_paye))
        return total

    @property
    def reste_a_percevoir(self):
        return self.total_attendu - self.total_encaisse

    @property
    def adresse_complete(self):
        parts = [self.adresse]
        if self.code_postal:
            parts.append(self.code_postal)
        if self.ville:
            parts.append(self.ville)
        return ', '.join(parts)


class Appartement(db.Model):
    __tablename__ = 'appartement'

    id = db.Column(db.Integer, primary_key=True)
    numero_porte = db.Column(db.String(20), nullable=False)
    type_appartement = db.Column(db.String(20), nullable=False)
    surface = db.Column(db.Numeric(10, 2), nullable=True)
    loyer_mensuel = db.Column(db.Numeric(10, 2), nullable=True)
    charges = db.Column(db.Numeric(10, 2), nullable=True, default=0)
    nb_pieces = db.Column(db.Integer, nullable=True)
    etage = db.Column(db.String(20), nullable=True)
    bien_id = db.Column(db.Integer, db.ForeignKey('bien_immobilier.id'), nullable=False, index=True)
    nom_entreprise = db.Column(db.String(200), nullable=True)
    charges_json = db.Column(db.Text, nullable=True)

    locataires = db.relationship('Locataire', backref='appartement', lazy=True)

    @property
    def locataire_actif(self):
        for loc in self.locataires:
            if loc.statut == StatutLocataire.ACTIF:
                return loc
        return None

    @property
    def charges_liste(self):
        if not self.charges_json:
            return []
        try:
            data = json.loads(self.charges_json)
            if not isinstance(data, list):
                return []
            cleaned = []
            for item in data:
                if not isinstance(item, dict):
                    continue
                libelle = str(item.get('libelle') or '').strip()
                montant_raw = item.get('montant')
                try:
                    montant_decimal = Decimal(str(montant_raw)).quantize(Decimal('0.01'))
                except Exception:
                    montant_decimal = Decimal('0.00')
                if libelle and montant_decimal >= 0:
                    cleaned.append({'libelle': libelle, 'montant': str(montant_decimal)})
            return cleaned
        except Exception:
            return []

    @property
    def total_loyer(self):
        return Decimal(str(self.loyer_mensuel or 0)) + Decimal(str(self.charges or 0))


class Locataire(db.Model):
    __tablename__ = 'locataire'

    id = db.Column(db.Integer, primary_key=True)
    nom = db.Column(db.String(100), nullable=False)
    prenom = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(200), nullable=True)
    telephone = db.Column(db.String(20), nullable=True)
    adresse_precedente = db.Column(db.String(300), nullable=True)
    depot_garantie = db.Column(db.Numeric(10, 2), nullable=True, default=0)
    date_debut_bail = db.Column(db.Date, nullable=True)
    date_fin_bail = db.Column(db.Date, nullable=True)
    statut = db.Column(db.Enum(StatutLocataire), default=StatutLocataire.ACTIF, index=True)
    appartement_id = db.Column(db.Integer, db.ForeignKey('appartement.id'), nullable=True, index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    paiements = db.relationship('Paiement', backref='locataire', lazy=True, cascade='all, delete-orphan')
    documents = db.relationship('DocumentLocataire', backref='locataire', lazy=True, cascade='all, delete-orphan')
    etats_lieux = db.relationship('EtatDesLieux', backref='locataire', lazy=True, cascade='all, delete-orphan')

    @property
    def nom_complet(self):
        return f"{self.prenom} {self.nom}"

    @property
    def loyer_actuel(self):
        if self.appartement:
            return self.appartement.loyer_mensuel
        return Decimal('0.00')

    @property
    def charges_actuelles(self):
        if self.appartement:
            return self.appartement.charges
        return Decimal('0.00')

    @property
    def total_mensuel(self):
        return Decimal(str(self.loyer_actuel or 0)) + Decimal(str(self.charges_actuelles or 0))

    def get_paiement_mois(self, mois, annee):
        for p in self.paiements:
            if p.mois == mois and p.annee == annee:
                return p
        return None

    def get_solde_mois(self, mois, annee):
        paiement = self.get_paiement_mois(mois, annee)
        if paiement:
            return self.total_mensuel - Decimal(str(paiement.montant_paye))
        return self.total_mensuel

    def get_arrieres(self, mois, annee):
        total_arrieres = Decimal('0.00')
        paiements_map = {(p.annee, p.mois): p for p in self.paiements}
        if not self.date_debut_bail:
            for (p_annee, p_mois), paiement in paiements_map.items():
                if (p_annee, p_mois) < (annee, mois):
                    reste = paiement.reste_a_payer
                    if reste > 0:
                        total_arrieres += reste
            return total_arrieres

        limit_period = (annee, mois)
        if self.statut == StatutLocataire.INACTIF and self.date_fin_bail:
            fin_next_m = self.date_fin_bail.month + 1
            fin_next_y = self.date_fin_bail.year + (1 if fin_next_m > 12 else 0)
            if fin_next_m > 12:
                fin_next_m = 1
            limit_period = min(limit_period, (fin_next_y, fin_next_m))

        mois_courant = self.date_debut_bail.month
        annee_courante = self.date_debut_bail.year
        total_mensuel = self.total_mensuel
        while (annee_courante, mois_courant) < limit_period:
            paiement = paiements_map.get((annee_courante, mois_courant))
            if paiement:
                reste = paiement.reste_a_payer
                if reste > 0:
                    total_arrieres += reste
            else:
                total_arrieres += total_mensuel
            mois_courant += 1
            if mois_courant > 12:
                mois_courant = 1
                annee_courante += 1
        return total_arrieres

    def est_a_jour(self, mois, annee):
        paiement = self.get_paiement_mois(mois, annee)
        if not paiement:
            return False
        return Decimal(str(paiement.montant_paye)) >= self.total_mensuel

    def get_quittance_mois(self, mois, annee):
        for q in self.quittances:
            if q.mois == mois and q.annee == annee:
                return q
        return None

    def get_historique_complet(self):
        historique = []
        paiements_map = {(p.annee, p.mois): p for p in self.paiements}
        quittances_map = {(q.annee, q.mois): q for q in self.quittances}

        if not self.date_debut_bail:
            sorted_paiements = sorted(self.paiements, key=lambda x: (x.annee, x.mois))
            arrieres_cumules = Decimal('0.00')
            solde = Decimal('0.00')
            for p in sorted_paiements:
                reste = p.reste_a_payer
                solde += reste
                historique.append({
                    'mois': p.mois,
                    'annee': p.annee,
                    'loyer': p.loyer_attendu,
                    'charges': p.charges_attendues,
                    'total': p.total_attendu,
                    'paye': p.montant_paye,
                    'reste': reste,
                    'date_paiement': p.date_paiement,
                    'statut': p.statut.value,
                    'paiement_id': p.id,
                    'quittance': quittances_map.get((p.annee, p.mois)),
                    'solde_cumule': solde,
                    'arrieres_avant': arrieres_cumules
                })
                if reste > 0:
                    arrieres_cumules += reste
            historique.reverse()
            return historique

        debut_mois = self.date_debut_bail.month
        debut_annee = self.date_debut_bail.year
        aujourd_hui = date.today()
        fin_mois = aujourd_hui.month
        fin_annee = aujourd_hui.year
        if self.statut == StatutLocataire.INACTIF and self.date_fin_bail:
            fin_mois = self.date_fin_bail.month
            fin_annee = self.date_fin_bail.year

        mois_courant = debut_mois
        annee_courante = debut_annee
        loyer_actuel = self.loyer_actuel
        charges_actuelles = self.charges_actuelles
        total_mensuel = self.total_mensuel
        arrieres_cumules = Decimal('0.00')
        solde = Decimal('0.00')

        while (annee_courante, mois_courant) <= (fin_annee, fin_mois):
            paiement = paiements_map.get((annee_courante, mois_courant))
            quittance = quittances_map.get((annee_courante, mois_courant))
            if paiement:
                reste = paiement.reste_a_payer
                solde += reste
                historique.append({
                    'mois': mois_courant,
                    'annee': annee_courante,
                    'loyer': paiement.loyer_attendu,
                    'charges': paiement.charges_attendues,
                    'total': paiement.total_attendu,
                    'paye': paiement.montant_paye,
                    'reste': reste,
                    'date_paiement': paiement.date_paiement,
                    'statut': paiement.statut.value,
                    'paiement_id': paiement.id,
                    'quittance': quittance,
                    'solde_cumule': solde,
                    'arrieres_avant': arrieres_cumules
                })
            else:
                reste = total_mensuel
                solde += reste
                historique.append({
                    'mois': mois_courant,
                    'annee': annee_courante,
                    'loyer': loyer_actuel,
                    'charges': charges_actuelles,
                    'total': total_mensuel,
                    'paye': Decimal('0.00'),
                    'reste': reste,
                    'date_paiement': None,
                    'statut': 'Impayé',
                    'paiement_id': None,
                    'quittance': quittance,
                    'solde_cumule': solde,
                    'arrieres_avant': arrieres_cumules
                })
            if reste > 0:
                arrieres_cumules += reste
            mois_courant += 1
            if mois_courant > 12:
                mois_courant = 1
                annee_courante += 1

        historique.reverse()
        return historique

    @property
    def solde_total(self):
        total = Decimal('0.00')
        for h in self.get_historique_complet():
            total += h['reste']
        return total

    @property
    def attestation_assurance(self):
        for doc in self.documents:
            if doc.type_document == 'assurance':
                return doc
        return None

    @property
    def baux(self):
        return [doc for doc in self.documents if doc.type_document == 'bail']



class DocumentLocataire(db.Model):
    __tablename__ = 'document_locataire'

    id = db.Column(db.Integer, primary_key=True)
    locataire_id = db.Column(db.Integer, db.ForeignKey('locataire.id'), nullable=False)
    type_document = db.Column(db.String(50), nullable=False)
    nom_fichier = db.Column(db.String(255), nullable=False)
    chemin_fichier = db.Column(db.String(500), nullable=False)
    date_validite = db.Column(db.Date, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class Garant(db.Model):
    __tablename__ = 'garant'

    id = db.Column(db.Integer, primary_key=True)
    locataire_id = db.Column(db.Integer, db.ForeignKey('locataire.id'), nullable=False)
    type_garant = db.Column(db.String(50), nullable=False, default='Particulier')  # 'Particulier', 'Assurance', 'État'
    nom = db.Column(db.String(100), nullable=False)
    prenom = db.Column(db.String(100), nullable=True)
    email = db.Column(db.String(200), nullable=True)
    telephone = db.Column(db.String(20), nullable=True)
    adresse = db.Column(db.String(300), nullable=True)
    numero_contrat = db.Column(db.String(100), nullable=True)
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    locataire = db.relationship('Locataire', backref=db.backref('garants', cascade='all, delete-orphan'))



class EtatDesLieux(db.Model):
    __tablename__ = 'etat_des_lieux'

    id = db.Column(db.Integer, primary_key=True)
    locataire_id = db.Column(db.Integer, db.ForeignKey('locataire.id'), nullable=False)
    type_etat = db.Column(db.Enum(TypeEtatLieux), nullable=False)
    date_etat = db.Column(db.Date, nullable=False)
    chemin_fichier = db.Column(db.String(500), nullable=True)
    releve_electricite = db.Column(db.String(50), nullable=True)
    releve_gaz = db.Column(db.String(50), nullable=True)
    releve_eau_froide = db.Column(db.String(50), nullable=True)
    releve_eau_chaude = db.Column(db.String(50), nullable=True)
    observations = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    photos = db.relationship('PhotoEtatLieux', backref='etat_lieux', lazy=True, cascade='all, delete-orphan')


class PhotoEtatLieux(db.Model):
    __tablename__ = 'photo_etat_lieux'

    id = db.Column(db.Integer, primary_key=True)
    etat_lieux_id = db.Column(db.Integer, db.ForeignKey('etat_des_lieux.id'), nullable=False)
    nom_fichier = db.Column(db.String(255), nullable=False)
    chemin_fichier = db.Column(db.String(500), nullable=False)
    description = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class Paiement(db.Model):
    __tablename__ = 'paiement'
    __table_args__ = (
        db.Index('ix_paiement_loc_periode', 'locataire_id', 'annee', 'mois'),
    )

    id = db.Column(db.Integer, primary_key=True)
    locataire_id = db.Column(db.Integer, db.ForeignKey('locataire.id'), nullable=False, index=True)
    mois = db.Column(db.Integer, nullable=False)
    annee = db.Column(db.Integer, nullable=False)
    montant_paye = db.Column(db.Numeric(10, 2), nullable=False, default=0)
    date_paiement = db.Column(db.Date, nullable=True)
    mode_paiement = db.Column(db.String(50), nullable=True)
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    @property
    def loyer_attendu(self):
        if self.locataire and self.locataire.appartement:
            return self.locataire.appartement.loyer_mensuel
        return Decimal('0.00')

    @property
    def charges_attendues(self):
        if self.locataire and self.locataire.appartement:
            return self.locataire.appartement.charges
        return Decimal('0.00')

    @property
    def total_attendu(self):
        return Decimal(str(self.loyer_attendu or 0)) + Decimal(str(self.charges_attendues or 0))

    @property
    def reste_a_payer(self):
        return self.total_attendu - Decimal(str(self.montant_paye))

    @property
    def statut(self):
        reste = self.reste_a_payer
        if reste <= 0:
            return StatutPaiement.PAYE
        elif Decimal(str(self.montant_paye)) > 0:
            return StatutPaiement.PARTIEL
        else:
            return StatutPaiement.IMPAYE


class AppelLoyer(db.Model):
    __tablename__ = 'appel_loyer'
    __table_args__ = (
        db.Index('ix_appel_loc_periode', 'locataire_id', 'annee', 'mois'),
    )

    id = db.Column(db.Integer, primary_key=True)
    locataire_id = db.Column(db.Integer, db.ForeignKey('locataire.id'), nullable=False, index=True)
    mois = db.Column(db.Integer, nullable=False)
    annee = db.Column(db.Integer, nullable=False)
    loyer_hc = db.Column(db.Numeric(10, 2), nullable=False)
    charges = db.Column(db.Numeric(10, 2), nullable=False, default=0)
    arrieres = db.Column(db.Numeric(10, 2), nullable=False, default=0)
    date_emission = db.Column(db.Date, default=date.today)
    date_echeance = db.Column(db.Date, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    locataire = db.relationship('Locataire', backref=db.backref('appels_loyer', cascade='all, delete-orphan'))

    @property
    def total(self):
        return Decimal(str(self.loyer_hc)) + Decimal(str(self.charges))

    @property
    def total_avec_arrieres(self):
        return self.total + Decimal(str(self.arrieres or 0))


class Quittance(db.Model):
    __tablename__ = 'quittance'
    __table_args__ = (
        db.Index('ix_quittance_loc_periode', 'locataire_id', 'annee', 'mois'),
    )

    id = db.Column(db.Integer, primary_key=True)
    locataire_id = db.Column(db.Integer, db.ForeignKey('locataire.id'), nullable=False, index=True)
    mois = db.Column(db.Integer, nullable=False)
    annee = db.Column(db.Integer, nullable=False)
    loyer_hc = db.Column(db.Numeric(10, 2), nullable=False)
    charges = db.Column(db.Numeric(10, 2), nullable=False, default=0)
    montant_paye = db.Column(db.Numeric(10, 2), nullable=False)
    public_ref = db.Column(db.String(24), unique=True, nullable=True, index=True)
    date_paiement = db.Column(db.Date, nullable=True)
    date_emission = db.Column(db.Date, default=date.today)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    locataire = db.relationship('Locataire', backref=db.backref('quittances', cascade='all, delete-orphan'))

    @property
    def total(self):
        return Decimal(str(self.loyer_hc)) + Decimal(str(self.charges))


class ConfigEmail(db.Model):
    __tablename__ = 'config_email'

    id = db.Column(db.Integer, primary_key=True)
    # --- MODIFICATION : On lie à l'utilisateur ---
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)

    email_expediteur = db.Column(db.String(200), nullable=False)
    mot_de_passe = db.Column(db.Text, nullable=False)
    serveur_smtp = db.Column(db.String(100), nullable=False, default='smtp.gmail.com')
    port_smtp = db.Column(db.Integer, nullable=False, default=587)
    use_tls = db.Column(db.Boolean, default=True)
    signature_data = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class ProgrammationAppel(db.Model):
    __tablename__ = 'programmation_appel'

    id = db.Column(db.Integer, primary_key=True)
    # --- MODIFICATION : On lie à l'utilisateur ---
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)

    mois = db.Column(db.Integer, nullable=False)
    annee = db.Column(db.Integer, nullable=False)
    date_envoi = db.Column(db.DateTime, nullable=False)
    tous_locataires = db.Column(db.Boolean, default=False)
    locataires_ids = db.Column(db.Text, nullable=True)
    recurrent = db.Column(db.Boolean, default=False)
    statut = db.Column(db.String(20), default='en_attente')
    email_expediteur = db.Column(db.String(200), nullable=True)
    sujet = db.Column(db.Text, nullable=True)  # Sujet personnalisé du mail
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def _user_active_locataires_query(self):
        """Retourne la requete des locataires actifs appartenant strictement a self.user_id."""
        from sqlalchemy import or_
        user_sci_ids = db.session.query(SCI.id).filter(SCI.user_id == self.user_id)
        return (
            Locataire.query
            .join(Appartement, Locataire.appartement_id == Appartement.id)
            .join(BienImmobilier, Appartement.bien_id == BienImmobilier.id)
            .filter(
                Locataire.statut == StatutLocataire.ACTIF,
                or_(
                    BienImmobilier.user_id == self.user_id,
                    BienImmobilier.sci_id.in_(user_sci_ids),
                ),
            )
        )

    def get_locataires(self):
        base_q = self._user_active_locataires_query()
        if self.tous_locataires:
            return base_q.all()
        if self.locataires_ids:
            import json
            try:
                ids = [int(i) for i in json.loads(self.locataires_ids)]
                if not ids:
                    return []
                return base_q.filter(Locataire.id.in_(ids)).all()
            except Exception:
                return []
        return []

    def get_description_cibles(self):
        if self.tous_locataires:
            return "Tous les locataires actifs"
        if self.locataires_ids:
            locataires = self.get_locataires()
            if len(locataires) == 1:
                return f"{locataires[0].nom_complet}"
            return f"{len(locataires)} locataires sélectionnés"
        return "Aucun destinataire"

    @property
    def locataires_count(self):
        if self.tous_locataires:
            return self._user_active_locataires_query().count()
        if self.locataires_ids:
            return len(self.get_locataires())
        return 0


class PrefillPdfHistorique(db.Model):
    __tablename__ = 'prefill_pdf_historique'

    id = db.Column(db.Integer, primary_key=True)
    locataire_id = db.Column(db.Integer, db.ForeignKey('locataire.id'), nullable=False)
    type_etat = db.Column(db.String(20), nullable=False)
    date_etat = db.Column(db.Date, nullable=False)
    nom_fichier = db.Column(db.String(255), nullable=False)
    chemin_fichier = db.Column(db.String(500), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    locataire = db.relationship('Locataire', backref=db.backref('prefill_pdfs', cascade='all, delete-orphan'))