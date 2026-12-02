# Un theta positif peut être effacé par 7,12 points de base d’IV

Un spread d’échéances peut combiner **gamma positif** (le delta augmente avec le spot) et **theta positif** (le mark augmente localement avec le temps écoulé). Sur le portefeuille ci-dessous, le passage d’un jour à spot et volatilité implicite (IV) constants rapporte **24,64 $**. Une hausse parallèle de seulement **0,071151 point d’IV**, soit **7,1151 points de base d’IV**, efface ce gain.

## Portefeuille et sensibilités à J0

SPY à **550 $**, taux continu de **4 %**, rendement continu du dividende de **1,2 %**. Black–Scholes européen, **100 actions par contrat**, maturités en jours calendaires sur 365. Les marks et les Greeks incluent le sens de chaque position et le multiplicateur. Le theta mesure la sensibilité au temps écoulé. Le vega et le rho sont exprimés pour une hausse d’un point de pourcentage de leur paramètre respectif.

| Sens | Option | Contrats | Strike ($) | Échéance (j) | IV (%) | Mark signé ($) | Delta (actions) | Gamma (actions/$) | Vega ($/pt d’IV) | Theta ($/j) | Rho ($/pt de taux) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Achat | Call | 1 | 550 | 14 | 15 | 673,8566 | 52,0196 | 2,4647 | 42,8963 | −25,1011 | 10,7155 |
| Achat | Put | 1 | 550 | 14 | 15 | 614,8469 | −47,9344 | 2,4647 | 42,8963 | −20,8904 | −10,3480 |
| Vente | Call | 2 | 550 | 90 | 30 | −6 873,8230 | −109,2936 | −0,9639 | −215,6861 | 39,8057 | −131,2709 |
| Vente | Put | 2 | 550 | 90 | 30 | −6 119,2227 | 90,1155 | −0,9639 | −215,6861 | 31,4750 | 137,2999 |
| **Total** | | | | | | **−11 704,3422** | **−15,0929** | **3,0017** | **−345,5796** | **25,2891** | **6,3965** |

## Point mort d’un jour

Chaque colonne donne le **P&L en dollars par rapport au mark initial à J0**, obtenu en réévaluant intégralement chaque jambe. Le spot, le taux et le rendement du dividende restent fixes. Dans le scénario combiné, les maturités passent à 13 et 89 jours et le même choc d’IV s’ajoute aux deux échéances.

| Jambe | J+1, IV constante ($) | J0, +1 point d’IV ($) | J+1, +0,071150851046 point d’IV ($) |
|---|---:|---:|---:|
| Call acheté, 14 j | −25,5282 | 42,8978 | −22,5867 |
| Put acheté, 14 j | −21,3171 | 42,8978 | −18,3757 |
| Calls vendus, 90 j | 39,9093 | −215,6734 | 24,6469 |
| Puts vendus, 90 j | 31,5780 | −215,6734 | 16,3155 |
| **Total** | **24,6419** | **−345,5512** | **0,0000** |

Le theta local vaut **+25,2891 $/jour** à J0. La réévaluation sur un jour entier donne **+24,6419 $**, soit **0,6472 $ de moins**, car la pente du mark en fonction du temps évolue pendant la journée. Diviser ce gain exact par la valeur absolue du vega à J0 donne **0,07130611 point d’IV**, soit **7,13061 pb**. Cette approximation dépasse le seuil exact de **0,01553 pb d’IV**.

## Robustesse à l’aplatissement de la courbe d’IV

L’IV moyenne reste à **22,5 %**. Chaque point d’aplatissement réduit l’écart entre les deux IV d’un point au total. Le choc de point mort est signé. Une valeur négative indique qu’une baisse d’IV est nécessaire pour compenser une perte liée au passage d’un jour.

| Réduction de l’écart (pts) | IV à 14 j / 90 j (%) | Gamma (actions/$) | Theta ($/j) | Vega ($/pt d’IV) | P&L à J+1, IV constante ($) | Choc de point mort (pt / pb d’IV) |
|---:|---:|---:|---:|---:|---:|---:|
| 0 | 15 / 30 | 3,0017 | 25,2891 | −345,5796 | 24,6419 | +0,071151 / +7,1151 |
| 1 | 15,5 / 29,5 | 2,8100 | 22,5887 | −345,6003 | 21,9094 | +0,063257 / +6,3257 |
| 2 | 16 / 29 | 2,6272 | 19,8879 | −345,6198 | 19,1766 | +0,055364 / +5,5364 |
| 5 | 17,5 / 27,5 | 2,1223 | 11,7839 | −345,6708 | 10,9764 | +0,031685 / +3,1685 |
| 15 | 22,5 / 22,5 | 0,7157 | −15,2405 | −345,7225 | −16,3683 | −0,047242 / −4,7242 |

Les deux signes positifs résistent à un aplatissement de **5 points**. Deux bascules distinctes apparaissent ensuite par dichotomie sur l’aplatissement, avec un encadrement initial de **5 à 15 points**.

- Le **P&L exact à J+1** s’annule dès **9,014534 points** d’aplatissement (**19,507267 % / 25,492733 %**). À cet endroit, le theta reste positif à **+0,9361 $/jour**. À ±0,05 point d’aplatissement autour du seuil, le P&L vaut respectivement **+0,1367 $** et **−0,1367 $**.
- Le **theta local** s’annule à **9,360927 points** (**19,680463 % / 25,319537 %**). Le gamma reste positif à **1,4729 actions/$**, mais le P&L à J+1 vaut déjà **−0,9472 $**. Sur les 151 points testés entre l’écart initial et la courbe plate, le plus petit gamma observé est **+0,7157 actions/$**.

## Contrôles numériques

La dichotomie du choc d’IV part de **[−1 ; +1] point d’IV**. Pour le portefeuille de référence, les P&L à J+1 aux bornes sont **+371,0037 $** et **−321,6660 $**. Les cinq couples d’IV ont une racine encadrée dans cet intervalle. Des tolérances sur la largeur de l’intervalle de **10⁻⁶ / 10⁻⁹ / 10⁻¹² point** donnent, sur le cas de référence, des seuils de **0,071151256561 / 0,071150850970 / 0,071150851046**. Le dernier P&L résiduel est de **+1,49 × 10⁻¹⁰ $**. Une intégration numérique indépendante du payoff actualisé confirme les cinq points morts avec un résidu absolu maximal de **1,41 × 10⁻¹⁰ $** dans ces calculs.

Les différences centrées estiment les Greeks à J0 pour chaque couple d’IV, avec des marks entièrement recalculés. Les valeurs sont données du pas le plus large au plus fin. Pas de spot **1 / 0,25 / 0,05 $**, de temps **0,25 / 0,0625 / 0,015625 jour** et d’IV **0,5 / 0,1 / 0,02 point**.

| Cas | Delta (actions) | Gamma (actions/$) | Theta ($/j) | Vega ($/pt d’IV) |
|---|---:|---:|---:|---:|
| Référence, 15 % / 30 % | −15,09592 → −15,09307 → −15,09289 | 3,00014 → 3,00158 → 3,00167 | 25,28738 → 25,28903 → 25,28914 | −345,57939 → −345,57956 → −345,57956 |
| Aplatissement au point mort exact à J+1 | −14,94202 → −14,94085 → −14,94078 | 1,52113 → 1,52176 → 1,52180 | 0,93378 → 0,93597 → 0,93610 | −345,71647 → −345,71679 → −345,71680 |
| 0,05 pt avant le zéro du theta | −14,93955 → −14,93843 → −14,93836 | 1,47929 → 1,47990 → 1,47994 | 0,13278 → 0,13498 → 0,13511 | −345,71869 → −345,71901 → −345,71903 |
| 0,05 pt après le zéro du theta | −14,93879 → −14,93769 → −14,93761 | 1,46523 → 1,46584 → 1,46588 | −0,13748 → −0,13527 → −0,13513 | −345,71939 → −345,71972 → −345,71974 |

**Interprétation.** Les jambes courtes en maturité apportent **+4,9294 actions/$** de gamma et coûtent **45,99 $/jour** de theta. Les jambes vendues à 90 jours retranchent **1,9278 actions/$** de gamma et apportent **71,28 $/jour** de theta. Elles portent aussi assez de vega négatif pour que quelques points de base d’IV effacent le gain d’un jour. Quand la courbe d’IV s’aplatit, le gain de temps se réduit alors que le vega net reste proche de **−346 $ par point d’IV**.
