import { useRef } from "react";

type Item = [title: string, text: string];

const TOPICS: Record<string, { title: string; intro: string; items: Item[] }> = {
  opportunite: {
    title: "Lire une carte d'opportunité",
    intro: "Chaque carte résume ce que le scan a calculé pour un titre. De haut en bas :",
    items: [
      ["Rang", "Position du titre dans le top du scan, après tous les ajustements."],
      ["Nom, ticker, cours et date", "Le dernier cours de clôture connu et le jour auquel il correspond. Les calculs s'arrêtent à cette date."],
      ["Secteur", "Le secteur d'activité. Le top est plafonné à quelques titres par secteur pour éviter de tout miser sur le même."],
      ["Score sur 100", "La note finale. Elle part du score technique, auquel s'ajoutent un bonus ou malus fondamental (±10 points au plus) et un bonus ou malus d'actualité (±10 points au plus). Au-dessus de 70, la configuration est nettement favorable ; autour de 50, elle est neutre."],
      ["Technique / Fondamentaux / Actualité", "Le détail de la note : la base technique, puis ce que les fondamentaux et l'actualité ont ajouté ou retiré. « coupé » : le bilan de l'IA a conclu qu'elle n'annonçait pas mieux que le hasard (ou à l'envers) ; son avis reste affiché et suivi, mais ne change plus la note."],
      ["Ligne « Classement »", "Comment le top a été choisi. Par défaut, par la note. Si la probabilité de faire mieux que l'ETF de référence s'est montrée fiable hors échantillon (40 séances), elle devient le premier critère et la note départage. Ces règles se recalculent à chaque scan, d'après les mesures de l'écran Simulation."],
      ["Risque (1 à 5 points)", "Mesure l'ampleur des variations du titre : volatilité sur 60 séances, plus un cran si le titre a perdu plus de 35 % depuis son plus haut d'un an. Un cran de plus si l'actualité est inquiétante ou si le marché est en tendance baissière."],
      ["Évolution passée (médiane)", "Ce que le cours a fait, dans le cas médian, après les situations passées où le score était comparable. C'est une mesure du passé, pas une prévision : le backtest a montré que suivre ces chiffres ne bat pas un ETF."],
      ["Fourchette « de … à … »", "La moitié centrale des résultats passés. Un quart des cas a fait pire que la borne basse, un quart mieux que la borne haute. Une borne basse négative veut dire que la perte est un scénario courant."],
      ["Horizon observé", "Le nombre de séances de bourse après lequel le gain a été le meilleur rapporté au temps immobilisé. Cinq séances font une semaine."],
      ["Faire mieux que l'ETF de référence", "La probabilité que le titre fasse mieux que l'ETF de référence — CAC 40 pour un univers parisien, Euro Stoxx 50 pour la zone euro — dividendes réinvestis, sur l'horizon observé, d'après les situations passées où le score technique était comparable. Elle est comparée au taux moyen de tous les titres : au-dessus, en vert. Sa fiabilité est mesurée dans l'écran Simulation ; « peu fiable » signifie que le score n'a pas fait mieux que le hasard hors échantillon."],
      ["Hausses passées", "La part des situations passées comparables qui se sont terminées en hausse. À 55 %, c'est à peine mieux que pile ou face."],
      ["Stop suggéré", "Un cours de protection, placé à deux fois l'amplitude quotidienne moyenne (ATR) sous le cours actuel. Si le titre descend jusque-là, le scénario haussier est invalidé et il vaut mieux vendre."],
      ["Les cinq barres", "Les composantes du score technique. Tendance : cours au-dessus de ses moyennes 50 et 200 séances. Momentum : MACD et performance sur 3 et 6 mois. Point d'entrée : titre en repli (stochastique bas, RSI modéré). Volumes : échanges supérieurs à la normale. Stabilité : faible volatilité."],
      ["Fondamentaux", "PER : prix de l'action rapporté au bénéfice (bas = bon marché). Croissance : évolution des bénéfices sur un an. Dette : en pourcentage des fonds propres. ROE : rentabilité des fonds propres. Un tiret signifie que la donnée n'est pas disponible."],
      ["Étiquette « Résultats dans X j »", "La société publie bientôt ses résultats. Le cours peut alors bondir ou chuter d'un coup, au-delà du stop."],
      ["Étiquette « Marché baissier »", "L'indice de référence est sous sa moyenne 200 séances. Historiquement, les signaux d'achat échouent plus souvent dans ce contexte."],
      ["« Mesuré sur N configurations »", "Le nombre de cas passés utilisés pour ces chiffres. Plus il est grand, plus la mesure est solide. « Sur l'ensemble de l'univers » signifie que le titre seul n'avait pas assez d'historique."],
      ["Bloc actualité", "L'avis d'une IA sur les titres de presse récents : sentiment de −1 (très négatif) à +1 (très positif), confiance dans cet avis, synthèse, éléments favorables (+) et défavorables (−). Les titres analysés sont listés en dessous."],
    ],
  },
  simulation: {
    title: "Lire l'écran Simulation",
    intro: "Le portefeuille est fictif : aucun ordre réel n'est passé. Les ordres s'exécutent au dernier cours de clôture.",
    items: [
      ["Valeur totale", "Liquidités plus valeur des titres détenus au dernier cours. Le pourcentage compare cette valeur au capital de départ."],
      ["Liquidités", "L'argent fictif non investi, disponible pour acheter."],
      ["Investi", "La valeur actuelle de l'ensemble des titres détenus."],
      ["Plus-values réalisées", "Le gain ou la perte des ventes déjà effectuées, frais déduits. Les positions encore ouvertes n'y figurent pas."],
      ["Frais", "Chaque achat et chaque vente coûte un pourcentage de l'ordre, comme chez un courtier. C'est pourquoi une position affiche une légère perte dès l'achat."],
      ["Net d'impôt si retrait", "Ce qu'il resterait du gain si vous retiriez tout aujourd'hui. Avant 5 ans de PEA, le gain est taxé à 31,4 % (12,8 % d'impôt sur le revenu et 18,6 % de prélèvements sociaux) et le retrait ferme le plan. Après 5 ans, seuls les prélèvements sociaux de 18,6 % restent dus. Tant que l'argent reste sur le plan, rien n'est prélevé."],
      ["Date d'ouverture du PEA", "Elle fixe le début du délai de 5 ans. Indiquez celle de votre vrai PEA pour un calcul réaliste."],
      ["Date d'achat", "Laissez vide pour acheter au dernier cours. Remplie, elle sert à saisir un achat déjà fait : il est passé au cours de clôture de ce jour-là (ou de la séance suivante si la Bourse était fermée), et la position date de ce jour. Le champ « Prix payé » permet alors de saisir le prix réellement payé par titre (hors frais) à la place du cours de clôture."],
      ["Prix de revient", "Le prix moyen payé par action, frais d'achat inclus."],
      ["+/− latente", "Le gain ou la perte d'une position encore ouverte, si elle était vendue au dernier cours (hors frais de vente)."],
      ["Stop / Objectif", "Repris de la recommandation au moment de l'achat : le cours de protection et le cours visé (cours d'achat plus gain estimé)."],
      ["Avancement", "Les séances écoulées sur la durée de détention prévue."],
      ["Modèle retenu et facteurs", "Deux façons de calculer la probabilité sont mises en concurrence pour chaque horizon : par tranches de score technique, ou par un modèle multi-facteurs (régression logistique) qui combine score technique, momentum sur 12 mois hors dernier mois, volatilité, écart à la moyenne 200 séances, repli sur un an et secteur. Celle qui prédit le mieux hors échantillon est retenue. L'effet d'un facteur est l'écart de probabilité entre le titre le mieux et le moins bien placé du jour sur ce facteur. Les horizons de 120 et 250 séances servent à vérifier si un signal existe sur le long terme."],
      ["Fiabilité des prédictions", "Vérifie si la probabilité « faire mieux que l'ETF de référence » des cartes tient ses promesses : chaque année récente est prédite avec ce que l'on savait avant elle, puis comparée à ce qui s'est produit. Le gain par rapport à « toujours le taux moyen » doit être positif pour que la probabilité serve à quelque chose."],
      ["L'avis de l'IA est-il utile ?", "Chaque avis de l'IA sur l'actualité est confronté à ce que le titre a fait face à l'ETF dans les 20 séances suivantes. Ces avis ne peuvent pas être rejoués sur le passé : le bilan se construit au fil des scans et ne conclut qu'avec assez d'avis. Si l'IA n'apporte rien, son bonus de ±10 points ne fait qu'ajouter du bruit au score."],
      ["Alerte « raison »", "Après le scan, une action détenue dont le score technique retombe sous 50, ou qui sort du top des opportunités, déclenche une alerte : la raison de l'achat a peut-être disparu."],
      ["Surveillance en séance", "Tant que l'appli est ouverte, de 9 h à 17 h 45 les jours de Bourse, le cours de vos positions est vérifié toutes les 5 minutes (différé d'environ 15 min). Un bandeau prévient si l'une passe sous son stop ou atteint son objectif. Rien n'est vendu : vous décidez."],
      ["Répartition par secteur", "La part de chaque secteur dans le montant investi, hors liquidités. Au-delà de 40 % sur un même secteur (hors ETF), une alerte « secteur » est émise après le scan, à partir de 3 actions détenues."],
      ["Étiquette stop / objectif / échéance", "La position a atteint l'un de ses trois seuils de sortie. C'est le moment de décider de vendre."],
      ["Pertinence des recommandations", "Chaque opportunité signalée est suivie jusqu'à sa durée de détention, puis son résultat réel (« Constaté ») est comparé au gain annoncé. Le taux de réussite et le résultat moyen ne portent que sur les recommandations arrivées à terme."],
      ["Verdict", "En cours : la durée n'est pas écoulée. Gagnante ou perdante : résultat à l'échéance. Stop touché : le cours est passé sous le stop avant l'échéance."],
    ],
  },
  etf: {
    title: "Lire l'écran ETF",
    intro: "Un ETF est un fonds coté qui reproduit un indice : en acheter une part revient à acheter tous les titres de l'indice d'un coup. Ils ne sont pas notés par le scan.",
    items: [
      ["Indice", "Ce que l'ETF reproduit. Le MSCI World couvre environ 1 400 grandes sociétés de pays développés ; le S&P 500, les 500 plus grandes américaines ; le CAC 40, les 40 plus grandes françaises."],
      ["Par an sur 1, 3, 5, 10 ans", "Le rendement annualisé sur la durée indiquée, dividendes réinvestis et frais de gestion de l'ETF déduits. Un tiret signifie que l'ETF n'existe pas depuis assez longtemps."],
      ["Volatilité", "L'ampleur des variations sur un an. Autour de 15 % pour un indice large ; plus haut pour un indice concentré comme le Nasdaq-100."],
      ["Perte maximale", "La plus forte baisse entre un sommet et le creux suivant depuis que l'ETF existe. C'est ce qu'il aurait fallu supporter sans vendre."],
      ["Historique depuis", "La date du premier cours disponible. Plus elle est récente, moins les chiffres sont représentatifs : un ETF lancé en 2024 n'a connu que des marchés favorables."],
      ["Versements programmés", "Investir la même somme chaque mois, quel que soit le cours. On achète plus de parts quand le marché est bas et moins quand il est haut, sans chercher le bon moment."],
      ["Total versé / Valeur finale", "Ce que vous auriez mis de votre poche, et ce que le plan vaudrait aujourd'hui s'il s'était terminé au dernier cours connu."],
      ["Rendement annuel", "Le taux annuel qui, appliqué à chaque versement depuis sa date, donne la valeur finale. Il tient compte du fait que les derniers versements ont eu peu de temps pour fructifier."],
      ["Net d'impôt", "La valeur après prélèvements si tout était retiré à la fin : 18,6 % des gains pour un plan de 5 ans ou plus, 31,4 % avant. Rien n'est dû tant que l'argent reste sur le PEA."],
      ["Pire moment", "Le mois où le plan valait le moins par rapport aux sommes versées. Il faut se demander si on aurait continué à verser ce mois-là."],
      ["Tous les départs possibles", "Le même plan rejoué en le démarrant chaque mois de l'historique. Le pire, le médian et le meilleur résultat montrent à quel point la date de départ compte, et la part des plans terminés en perte."],
      ["Indices", "Le CAC 40, l'Euro Stoxx 50, le S&P 500 et le Nasdaq-100 ne s'achètent pas directement, mais leur historique remonte à plusieurs décennies. Ils servent à éprouver un plan sur les crises de 2000 et de 2008, que les ETF récents n'ont pas connues. Ils ignorent les dividendes (résultat un peu pessimiste) et les indices américains sont en dollars."],
      ["Répartition", "Un plan peut porter sur plusieurs supports, chacun avec son pourcentage. Chaque versement est réparti selon ces pourcentages."],
      ["Rééquilibrage annuel", "Une fois par an, on revend ce qui a le plus monté pour racheter ce qui a le moins monté, afin de revenir aux pourcentages choisis. Cela maintient le niveau de risque voulu, au prix de quelques frais."],
      ["Frais par ordre", "Un pourcentage du montant, un minimum par ordre, ou un forfait. Sur de petits versements, un minimum de 1 ou 2 € pèse bien plus qu'un pourcentage : essayez les deux."],
      ["Résultat selon la date de départ", "Chaque point de la courbe est un plan identique démarré un autre mois. Les creux correspondent aux plans qui se sont terminés en pleine crise."],
      ["Mode objectif", "L'inverse du simulateur : vous donnez la somme visée, nette d'impôt et en euros d'aujourd'hui, et il calcule le versement mensuel qui aurait suffi. Défavorable : suffisant dans 9 périodes passées sur 10. Médian : une sur deux. Favorable : seulement les meilleures."],
      ["Inflation", "100 000 € dans vingt ans n'achèteront pas ce qu'ils achètent aujourd'hui. Le mode objectif relève la cible pour conserver le même pouvoir d'achat."],
      ["Limite", "Le passé ne dit pas l'avenir. Ces chiffres décrivent ce qui s'est produit, pas ce qui se produira."],
    ],
  },
  backtest: {
    title: "Lire un backtest",
    intro: "Le backtest rejoue la stratégie sur le passé : acheter les titres les mieux notés, les revendre au stop ou à l'échéance, frais inclus.",
    items: [
      ["Rendement total", "Le gain cumulé sur toute la période."],
      ["Rendement annualisé", "Le gain moyen par an qui donnerait le même résultat. C'est le chiffre à comparer entre la stratégie et les références."],
      ["Perte maximale", "La plus forte baisse entre un sommet et le creux suivant. Elle indique ce qu'il aurait fallu supporter au pire moment."],
      ["Volatilité", "L'ampleur des variations annuelles. Plus elle est élevée, plus le parcours est heurté."],
      ["Ratio de Sharpe", "Le rendement obtenu par unité de risque. Au-dessus de 1, c'est bon ; sous 0,5, le risque est mal payé."],
      ["Univers équipondéré", "Ce qu'aurait donné l'achat de tous les titres de l'univers à parts égales, sans frais. Si la stratégie ne fait pas mieux, le score n'apporte rien."],
      ["ETF de référence", "Ce qu'aurait donné un simple ETF indiciel, la solution la plus facile à mettre en œuvre."],
      ["Objectif de gain", "Vend dès que le cours touche le gain visé en séance (ou à l'ouverture s'il l'a dépassé d'un coup). 0 = pas d'objectif : sortie au stop ou à l'échéance."],
      ["Stop suiveur", "Le stop remonte chaque soir à N × ATR sous la clôture et ne redescend jamais. Il remplace l'échéance : la position reste tant que la hausse continue."],
      ["Comparer les sorties", "Rejoue la même stratégie avec cinq façons de vendre : échéance seule, objectif +10 %, +20 %, +30 %, stop suiveur. C'est la réponse chiffrée à « quand vendre ? » sur l'historique réel."],
      ["Taux d'investissement", "La part moyenne du capital réellement placée. S'il est faible, la stratégie est souvent restée en liquidités."],
      ["Sorties au stop", "La part des positions vendues sur leur stop plutôt qu'à l'échéance."],
      ["Limites", "Les sociétés sorties de l'indice ne sont pas testées (résultats embellis), et ni les fondamentaux ni l'actualité ne sont rejoués."],
      ["Validation walk-forward", "Un test plus sévère que le backtest. Le réglage de chaque stratégie est choisi sur 3 ans, puis appliqué à l'année suivante, qu'il n'a jamais vue. On avance d'un an et on recommence. Seules les années de test comptent : un réglage qui n'a marché que par hasard ne tient pas cette épreuve."],
      ["Momentum 12 mois", "Acheter les titres qui ont le plus monté sur un an, en ignorant le dernier mois."],
      ["Faible volatilité", "Acheter les titres dont le cours varie le moins."],
      ["Sélection automatique", "Chaque année, suit la stratégie qui avait le mieux marché sur les 3 années précédentes. C'est ce que donnerait le réflexe de se fier au meilleur backtest."],
      ["Années gagnées", "Le nombre d'années de test où la stratégie a fait mieux que l'ETF."],
      ["Rotation", "La part du portefeuille vendue et rachetée chaque année. À 200 %, tout le portefeuille change deux fois par an, et les frais suivent."],
      ["Verdict", "Une stratégie n'est retenue que si elle bat à la fois l'ETF et l'univers équipondéré en rendement annualisé, et l'ETF au moins 6 années sur 10. La règle est fixée avant de voir les résultats."],
    ],
  },
};

export default function Tuto({ topic }: { topic: keyof typeof TOPICS }) {
  const ref = useRef<HTMLDialogElement>(null);
  const t = TOPICS[topic];
  return (
    <>
      <button type="button" className="ghost" onClick={() => ref.current?.showModal()}>? Tuto</button>
      <dialog ref={ref} className="tuto" onClick={(e) => e.target === ref.current && ref.current?.close()}>
        <header>
          <h2>{t.title}</h2>
          <button type="button" className="ghost" onClick={() => ref.current?.close()} aria-label="Fermer">✕</button>
        </header>
        <p className="muted">{t.intro}</p>
        <dl>
          {t.items.map(([title, text]) => (
            <div key={title}><dt>{title}</dt><dd>{text}</dd></div>
          ))}
        </dl>
      </dialog>
    </>
  );
}
