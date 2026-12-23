# From port assignments to population bounds

Enumerate all nonclashing occupied subsets through four waters. For each physical host port choose either no user or exactly one eligible user. Combine these with three-way decisions on each potential water link. A bit-set transitive closure finds the components which must intersect the host mask. Check donor and acceptor limits separately before counting the configuration. At each occupancy retain total mass, connected mass and connected mass with a contact on each possible last site. Energy maxima are not assumed to lie on nested sets.

For a run, form the transient generator Q on sizes 1–3, including killing rates to both boundaries in its diagonal. Solve with -Q for the four right-hand sides: total connected exit rate, connected exit rate with contact on the new site, all four-water exit rates, and a vector of ones. Average over the first jump distribution out of the empty set. Reweight the first jump by the success committor for successful trajectories. A separate enumeration of three additional jumps gives the monotone and modal paths, weighted by the final connected fraction.

For the inverse problem pool the joint and success probabilities before dividing. All calibration constraints become linear because the denominators are positive. Enumerate vertices by active constraints and optimize the success difference there. For a difference of two ratios, fix the ratio of the two denominators at an optimum. On this hyperplane the difference is a single linear fraction, with an extremum at a vertex of the section. Such a vertex is an original vertex or lies on an edge. Thus checking all vertex pairs suffices. Along a segment the derivative is a difference of constants divided by positive squared affine functions. Check endpoints and any interior stationary point. A vertex-only search misses the dry direct upper endpoint.

The masks are an idealized perturbation. The original contact record cannot alone identify a suppression effect in a physical sample. The additional coordinates, port identities and rates are scenarios, not crystallographic or kinetic observations.

## Three instrument modes

For specimen weights p define S_r(p) as the success mass in native run r. Probe j has run r and numerator equal to the sum over pockets of p_i times the pocket success probability in r times its conditional probe frequency in r. Divide by S_r(p). A common vector of pocket weights therefore induces two different vectors of success shares. The design target is T(p), the pooled joint probability divided by the pooled success probability, both in dry1.

For any selection maximize T(p_H) minus T(p_L) over two calibrated specimens admitting one common observation. This is equivalent to maximizing the posterior width. Every pair is feasible for some observation, if it satisfies the measurement model, and the endpoints at a worst observation are themselves such a pair.

Write L for the matrix of common drift loadings. In shared mode it has one column. In triple mode it has two. Half the difference between the two drift vectors is some h in the unit box. Pair compatibility is precisely the componentwise condition

    |(u(p_H) - u(p_L))/2 + L h| <= radius.

Necessity follows by subtraction. Conversely choose drifts h and -h and take the midpoint of the two true frequency vectors as the common observation. The remainders cancel the displayed residuals, so both specimens are admissible. For separate drifts each channel instead has an effective radius equal to the sum of its remainder radius and the absolute loading. A positive loading in one channel does not imply a positive loading in another.

## Bounding the maximum

Choose the native run used by the most selected channels. Map each pocket vector to its shares q among successes under that run. The inverse divides each share by the corresponding pocket success rate and renormalizes. This projective map takes the calibrated polytope to a polytope whose vertices are the transformed original vertices. Both specimens keep their own unit-sum constraints. Calibration remains linear, since all denominators are positive. The channels of the chosen run are now linear in q. Up to one other selected channel and the target on each side are ratios of linear forms. They are evaluated in their own respective runs.

For a remaining fraction, scale the range of its value z to [0,1] and write A(q) = z D(q). Obtain initial ranges by evaluating the calibrated vertices. The bounding LP uses z as a variable and contains the linear observation and drift constraints. Over z in [l,h] and D in [a,b], the graph lies between the two lower planes l D + a z - l a and h D + b z - h b and the two upper planes l D + b z - l b and h D + a z - h a. This follows by expanding products of signed distances to the box edges. Replacing each product by those inequalities gives an upper bound on the true width. The LP leaves the two compositions separate but couples them through the joint readout inequalities.

The reference code implements a two-phase simplex method in pure Python. Explore the largest remaining upper bound first. Split one interval at its midpoint, prioritizing the fraction whose equation has the largest normalized error. To get feasible lower bounds, evaluate the actual ratios at LP solutions and at successive tangent-LP candidates. Reject candidates that violate the original calibration or the joint observation constraints. The tangent approximations never serve as upper bounds. Stop when no pending upper bound can improve the best feasible width by more than 3e-8. This is a floating-point calculation. Separate author-side checks with a different LP implementation and unscaled frequency variables put the upper bounds within 2e-8 of the stored witnesses on both data sets. The smallest winner gap exceeds 0.0005.

On the public data the best shared pair is anchor+initial at 0.04573215, and the separate control also selects anchor+initial at 0.05670545. The three-channel instrument wins with anchor+bridge+initial at 0.04017690. On the alternate data shared wins with initial+route at 0.05951959, against 0.06184728 for bridge+initial+route. The extra common detector drift can outweigh the information gained by measuring a third channel.


## Two-stage routing

For a fixed follow-up, consider two candidate mixtures, labelled by increasing target. Retain only pairs whose target gap reaches the specified limit. In each channel i, a candidate with drift b admits an interval of reported values centred on its true frequency plus loading_i times b and extending one radius either way. Intersect the two intervals separately for each channel. A pair can give a common record only if both intersections are nonempty. This test is sufficient for the fixed readings before imposing the routing decision, since both remainders are free. Write [a,z] for the pilot intersection. A different pilot remainder cannot be drawn for the comparator.

With zero threshold error the smallest below-branch threshold supporting this pair of explanations is a + max(k b_low, k b_high). The largest above-branch threshold is z + min(k b_low, k b_high). Take the minimum of the former over all such pairs and the maximum of the latter. These extrema exist by compactness and positive success denominators. Conversely their witnesses at readings a or z and any point in the second intersection prove unsafety. With a common branch restriction, the fixed-panel midpoint construction need not attain an edge. Retain both absolute drifts even when only their difference was needed in the fixed-panel comparison.

Use the earlier branch bounds with two absolute drift variables. The target gap is now an inequality. For below, impose all four lower bounds on the edge obtained by pairing either stock's lower endpoint of the pilot interval with either stock's comparator drift term. For above, reverse the inequalities with the two upper endpoints. Maximize the negative of the below threshold, or the above threshold itself. The threshold objective is linear and the fractional observation relations have the same bilinear bounds as before. The reference stops at an absolute objective gap of 2e-9 here. Recompute each candidate with the original unrounded mixtures and test actual intersection, calibration and target gap before accepting it as an incumbent.

A larger threshold can only admit more records below. A smaller one can only admit more above. Even if an alternative explanation uses a different threshold error, both can therefore use +J below or -J above. Safety requires c + J < L and c - J > H. For a given assignment the midpoint of H and L equalizes the clearances and gives the largest signed margin (L-H)/2. A positive margin is necessary and sufficient for feasibility. Its endpoint is excluded by the equality rule.

On the public case, the below follow-up is bridge and the above follow-up is anchor. Using the calibrated signal gives a negative margin of about -0.0000339903. Using the raw comparator gives a positive margin near 0.0002867081 and a threshold near 0.297270187. The raw decision adds information about drift, even though the reported readings still use the same model. A fixed shared pair cannot reach the requested strict guarantee. On the alternate input route replaces bridge and the raw centre moves to 0.228564958. The threshold study is a separate two-aliquot design and leaves the static three-mode recommendation unchanged.

## Repeated seeding

At each fixed gate solve the original killed jump process with a new set of attempt frequencies. Multiply each singleton's initial probability by its connected-exit and connected-direct committors before summing anything over singleton labels. This produces a 13-category probability vector. The failure row includes both return to empty and disconnected arrivals. The two readout heads apply different stochastic matrices estimated from the corresponding standards.

For each layout and each of three possible pulse increments, average the outer product of first and second display probabilities over a uniform initial gate, with the increment applied to the second gate. The 18 resulting columns form a linear response to the requested joint masses. The reference uses a weighted least-squares fit with an equality on total mass, removing a negative variable and resolving until nonnegative. This is a feasible estimator on these records, without any requirement that it minimize a particular loss. Joint masses already include the layout share.

A stationary one-episode measurement cannot distinguish any pulse direction. With ideal event readings, interchanging the two moving masses transposes each same-run pair distribution, preserving every unordered cell and autocorrelation. The two heads need separate calibration before interpreting such symmetry. Public stocks J and K illustrate this ambiguity. Conditional on the p0 screen their masked direct fractions are about 0.365 and 0.254. Reversing the drive exchanges them. H has strong local circulation despite zero net drift. G moves reversibly and M is frozen.

For each schedule start with one third of each layout's mass in each gate. Multiply state masses by the likelihood of the allowed display set, then advance the surviving masses by each pulse within their layout. Use its conditional step probabilities, swapping the moving entries for reverse pulses. Do not draw a new layout or reinitialize the gate. Final summations give surviving mass, successful mass and joint direct mass. Divide the latter by successful mass, not by the number screened. These are synthetic predictions only.


## Interpreting a pulse train

In the independent study each pocket has a direction preference and a memory. Track joint mass across the three gate states and the two orientations, without normalizing selected samples in the middle. Apply a diagonal display-likelihood filter before each burst. Sum over the final hidden states to obtain retained, retained and successful, and retained successful direct fractions. Only form conditional probabilities after mixing pocket types.

A forward and a reversed step cancel when the two intrinsic signs agree. Their signed correlation at distance d is b² r^d. The mean of b² is known from the bias histogram. The echoes give three additional moments. The four distinct r levels give an invertible Vandermonde system for the mass-weighted second moment of b in each memory class. This does not generally determine the full table. Within each column write the low and high masses as affine functions of the middle mass using the known column sum and second moment. Eliminate one middle mass by the middle row sum. Check positivity and, when available, common-offset consistency via intersection of zero-shift intervals. Intersect triples of the resulting half-space boundaries.

For one comparison write the objective as A/B − C/D with all forms linear and B,D positive. Hold B/D at its value at an optimum. On that slice the contrast is linear fractional, so there exists an equally good slice vertex. It lies on a vertex or edge of the original polytope. It is therefore sufficient to check all original vertices and all their pairwise segments. Extra diagonals are feasible and harmless. Along a segment the derivative is a constant over B² minus another constant over D². With like signs the interior stationary point follows from a linear equation after square roots. With unlike signs there is no such nonconstant stationary point.

The independent calibration model allows opposing decisions despite identical short observations. Long selective trains test higher correlations, and the two programs use distinct selected populations. Optimizing their rates independently would incorrectly allow two different lots. This inference concerns the simulated ensemble alone.



## Disturbance by the recording instrument

Given the middle gate of an echo and a fixed allowed-display list,
calculate the conditional trigger chance p. For a physical trigger this
requires the joint mass of true positive events and accepted displays.
Use the same gate-dependent distribution as for the test, before the
reversal. The transmitted mean sign factor of this exposure is
1-p+p x for L, and similarly for R. Selection itself is independent
of x,y because the gate stays fixed and governs the episode.

With a uniform starting gate, the first tick's sign conditional on the
middle gate remains symmetric. The two flanking commands return the gate
iff their intrinsic steps are identical. Thus twice the conditional return
probability minus one is b² r times the expected product of transmitted
factors. The reference screens alternative trigger laws by their fits to
single-exposure measurements. Distinct selection patterns matter.

Means alone do not determine persistent multi-head effects. The full
calibration only needs to identify how to average polynomials of degree
at most three in each property. Use evaluations at 16 tensor nodes as
coordinates for such polynomials. Fit the associated averaging weights
to all echo counts, preserving normalization. The weights may be signed:
they represent an integrating functional, not hypothesized physical
population fractions. In the future experiment the six gate/sign masses
remain polynomials in those degrees during propagation. Compute passage,
success and fourth-contact joint masses before forming any ratios. Sum
over both true and displayed labels when building each noisy screen.
The same integration weights apply with one head shielded. There is
no general recovery of the full distribution or of higher moments.

### Bounding the shielding effect beyond the calibration lengths

Keep the trigger estimates for this separate sensitivity calculation.
For each exposure the gate is fixed and the keep probability depends
only on gate and detector, not on orientation or response. Given keep,
let p be the probability that a kick is triggered. The expected sign
is multiplied by 1-p+p*x on L and analogously on R. A shield makes this
factor one. Gate selection after the first + gives sign mean b*r.
Thus return probability is one half plus b²*r/2 times the product of
factors. Calibration with a uniform starting gate has the same formula
for return: the first and last step directions must be opposite and
conditioning on the intermediate gate preserves the initial direction
mixture. The selected fraction cancels before population averaging.
For the final episode multiply the change in return probability by
the difference in true direct yield at the two reachable gates.

Take two independent candidate population measures and maximize their
difference in target. First impose only the two upper bounds on the
lane differences. Repeat with just the two lower bounds. For any dial,
the two optimizing pairs, or their convex mixture, give a shared meter
reading with gap at least the lesser optimum. Conversely in the program
with the smaller optimum, the two lane dual multipliers have common
sign. Their sum gives the signed meter weight; their normalized absolute
values determine the setting (either setting if both vanish). Integrating
the two affine majorants against arbitrary compatible populations gives
the required matching upper bound. A common mixture coefficient must
be used for high and low when interpolating pairs.

Our solver starts both linear programs with a small candidate set.
It reconstructs the response polynomials by tensor interpolation and
prices the entire square using subdivided Bernstein bounds. Where a
dual wall fails, add the corresponding points to both candidate sets.
Pad the final intercepts to cover the global violations and keep the
better upper bound. The separate checker builds the polynomials by
directly multiplying degree-one factors and evaluates candidate atoms
by their Bernstein basis. Its adaptive subdivisions apply the announced
certificate rule, irrespective of the solver's choice of nodes.
