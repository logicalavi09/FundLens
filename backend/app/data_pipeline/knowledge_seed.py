"""Built-in educational documents seeded into the RAG knowledge base.

These notes are authored by the FundLens team for educational purposes only.
They are not regulatory text, AMFI publications or investment advice.
"""

from __future__ import annotations

from datetime import date

SEED_SOURCE = "FundLens educational note"
SEED_PUBLICATION_DATE = date(2026, 1, 1)

SEED_DOCUMENTS: list[dict] = [
    {
        "title": "How to read a mutual fund NAV",
        "doc_type": "fundlens_guide",
        "source": SEED_SOURCE,
        "publication_date": SEED_PUBLICATION_DATE,
        "content": """
Net Asset Value (NAV) is the per-unit value of a mutual fund scheme. It is calculated by taking the
scheme's total assets, subtracting liabilities and expenses, and dividing by the number of units
outstanding. AMFI publishes scheme NAVs daily on business days.

A NAV is a price per unit, not a measure of quality or return. A fund with a NAV of 15 and a fund with a NAV
of 150 are not "cheap" or "expensive" relative to each other: both started at 10 per unit when the scheme was
launched (or at another base value), and the NAV level shows how much per-unit value has accumulated since
launch, including splits or dividends. What matters for performance is how the NAV changed over time, not its
absolute level.

Growth option schemes reinvest income, so their NAV reflects total growth of the underlying portfolio. IDCW
(income distribution cum capital withdrawal) options may pay out distributions, which reduce NAV when paid, so
IDCW NAV series are not directly comparable with growth NAV series. FundLens computes analytics on
growth-option NAV histories.

Direct and regular plans of the same scheme hold the same underlying portfolio but differ in expense
structures: direct plans do not include distributor commissions. FundLens stores each plan separately and
lets you filter by plan when exploring funds.

FundLens sources NAV data from AMFI files and stores the series as daily observations. Analytics always state
the history window and the number of observations used.
""".strip(),
    },
    {
        "title": "CAGR: compound annual growth rate explained",
        "doc_type": "fundlens_guide",
        "source": SEED_SOURCE,
        "publication_date": SEED_PUBLICATION_DATE,
        "content": """
Compound Annual Growth Rate (CAGR) converts a total return over a period into a smoothed annual rate: the
constant yearly rate that would take the starting NAV to the ending NAV over that period. It answers "how fast
did this investment grow per year on average if it had grown at a steady rate?".

CAGR is useful because it makes periods of different lengths comparable. A 40% total return over three years
is a smaller annual rate than a 40% total return over two years. FundLens uses a 365-day year convention: when
converting a holding-period return to annual terms it takes the holding-period return plus one, raises it to
the power of 365 divided by calendar days, and subtracts one.

Important limitations:
1. CAGR depends only on the start and end NAV. It ignores everything that happened in between, including deep
   drawdowns and long recoveries that would have tested an investor's patience.
2. It assumes a lump-sum investment held for the entire period. A systematic investment plan (SIP) would have a
   different experience because units are bought at different NAVs.
3. It is a purely historical calculation, not a forecast. Future returns cannot be inferred from past CAGR.
4. It is computed before taxes and before any exit load; it reflects the scheme's NAV net of ongoing expenses.
5. A short period can produce a flattering CAGR that is unlikely to persist.

FundLens reports trailing 1-year, 3-year and 5-year CAGR plus CAGR since inception, and marks a metric as
insufficient data when the NAV history does not cover the full window. The value is stored as a decimal
fraction, so 0.1234 means 12.34% per year.
""".strip(),
    },
    {
        "title": "Volatility and standard deviation",
        "doc_type": "fundlens_guide",
        "source": SEED_SOURCE,
        "publication_date": SEED_PUBLICATION_DATE,
        "content": """
Volatility measures how much a fund's daily NAV returns tend to swing around their average. FundLens
computes the sample standard deviation of daily returns and annualizes it by multiplying by the square root
of 252 trading days. The result is a standard-deviation figure expressed as an annual percentage: higher
values mean wider day-to-day swings.

Volatility is a common proxy for risk, but it is an incomplete one:
1. It treats upward and downward swings equally. A fund can have high volatility because of sharp gains as
   well as losses.
2. It is backward-looking: it summarizes historical dispersion and says nothing certain about future swings.
3. It depends on the measurement window. A calm period produces lower volatility than a turbulent one; the
   same fund can look very different over 1-year, 3-year and 5-year windows.
4. It says nothing about the direction of returns. A fund can be volatile and still deliver strong long-term
   returns, or volatile and produce poor ones.

FundLens requires at least 30 daily observations before reporting annualized volatility for a window. When
history is shorter, the metric is reported as insufficient data with a reason rather than estimated.

Because volatility is computed from NAV returns, it reflects the scheme's net asset value after ongoing
expenses. Comparing volatility across funds only makes sense when the windows and data frequency are
similar, which FundLens enforces by using the same methodology for every fund.
""".strip(),
    },
    {
        "title": "Maximum drawdown and recovery",
        "doc_type": "fundlens_guide",
        "source": SEED_SOURCE,
        "publication_date": SEED_PUBLICATION_DATE,
        "content": """
Maximum drawdown measures the worst peak-to-trough decline in NAV over a period. For each observation the
running peak is the highest NAV seen so far; the drawdown at that point is the NAV divided by the running
peak minus one. The maximum drawdown is the most negative of those values, so it is reported as a decimal
fraction from 0 down to -1: -0.25 means the fund fell 25% from a peak before recovering.

Maximum drawdown tells you how severe the worst historical decline was, and when it happened. It helps put
volatility into context: two funds with similar volatility can have very different worst declines depending
on whether losses were clustered together. FundLens also records the peak date and trough date for each
window.

Limitations to keep in mind:
1. It is based only on the NAV history available. A drawdown before the history window, or one that has not
   happened yet, is not reflected.
2. A fund can be at a drawdown on the last day of the data; the metric still measures the temporary decline
   from the peak even if recovery has not yet occurred.
3. It ignores investor behaviour: many investors realize losses by selling during drawdowns, turning a
   temporary decline into a permanent loss.
4. The number is NAV-based and does not include taxes or exit loads.

FundLens reports maximum drawdown separately for each available window (1-year, 3-year, 5-year and since
inception) rather than a single number, because the worst decline in a short window can look very different
from a multi-year figure.
""".strip(),
    },
    {
        "title": "Sharpe ratio: risk-adjusted return basics",
        "doc_type": "fundlens_guide",
        "source": SEED_SOURCE,
        "publication_date": SEED_PUBLICATION_DATE,
        "content": """
The Sharpe ratio compares a fund's excess return with the volatility taken to earn it. At its simplest, it is
the annualized return above a risk-free rate divided by annualized volatility. A higher Sharpe ratio means
more return per unit of volatility over the measured period; a negative value means the fund earned less than
the risk-free alternative while still fluctuating.

FundLens computes Sharpe ratio from daily returns within each trailing window using the assumptions documented
in its methodology: a default annual risk-free rate of 6.5% converted to a daily rate, and 252 trading days
per year. The exact risk-free rate used is stored with the metrics payload so results are reproducible.

How to interpret it carefully:
1. The Sharpe ratio is backward-looking. A high historical Sharpe does not guarantee good future risk-adjusted
   returns.
2. It penalizes all volatility, including volatility from gains. Two funds can have the same Sharpe ratio for
   very different reasons.
3. The result depends heavily on the assumed risk-free rate and the measurement window. Different data
   providers use different assumptions, so Sharpe ratios from different sources are often not comparable.
4. It assumes returns are normally distributed and does not distinguish between downside risk and upside
   swings. Other measures such as Sortino ratio focus only on downside volatility.
5. A negative Sharpe ratio is hard to compare across funds: a more negative ratio can simply reflect higher
   volatility for the same shortfall.

FundLens requires at least 60 daily observations in a window before reporting Sharpe ratio. If the history is
shorter, the metric is shown as insufficient data.
""".strip(),
    },
    {
        "title": "Rolling returns: why they matter more than point-to-point returns",
        "doc_type": "fundlens_guide",
        "source": SEED_SOURCE,
        "publication_date": SEED_PUBLICATION_DATE,
        "content": """
A single point-to-point return depends on the exact dates chosen: a fund that happened to end on a market
peak looks better than one measured into a temporary trough. Rolling returns reduce that luck by computing the
return of every overlapping period of a fixed length across the available history and summarizing the
distribution.

For example, for 3-year rolling returns with daily steps, every business day with a NAV that is at least three
years after the first observation starts its own 3-year window, and the annualized return of each window is
calculated. FundLens summarizes the distribution with the minimum, median, maximum, mean and the percentage
of windows with positive returns, and reports how many windows were available.

What rolling return statistics tell you:
1. The median shows the typical experience for an investor over that horizon.
2. The minimum and maximum show the range of outcomes across different start dates, which is a simple view of
   sequence-of-returns uncertainty.
3. The percentage of positive windows gives a flavour of consistency over that horizon.

Limitations:
1. Overlapping windows use much of the same data, so the results are correlated and the effective number of
   independent periods is smaller than the observation count suggests.
2. The range depends on the market regimes included in the available history. A period without a severe bear
   market can flatter every fund.
3. Rolling returns are still historical and do not predict future outcomes.
4. Shorter windows (such as 1-year rolling) show much wider dispersion than longer windows.

FundLens computes rolling 1-year, 3-year and 5-year windows with daily steps and requires a minimum number of
complete windows before reporting statistics.
""".strip(),
    },
    {
        "title": "Direct vs regular plans and expense ratio basics",
        "doc_type": "fundlens_guide",
        "source": SEED_SOURCE,
        "publication_date": SEED_PUBLICATION_DATE,
        "content": """
Mutual fund schemes are commonly offered in two plans: regular and direct. Both plans of the same scheme hold
the same underlying portfolio managed by the same fund manager. The difference is how you invest in them.
Regular plans are bought through distributors, and the distributor's commission is paid from the scheme's
assets as part of expenses. Direct plans are bought directly from the asset management company, so no
distributor commission is included. As a result, direct and regular plans have different NAV series and
different expense ratios, which is why they should not be mixed when comparing funds over time.

The expense ratio is the annual fee a scheme charges for managing and operating the fund, expressed as a
percentage of average net assets. It covers items such as fund management fees, administrative costs and
(in regular plans) distribution expenses. Because the expense ratio is charged against the scheme's assets,
it reduces daily NAV. Over long periods, a higher expense ratio compounds into a larger drag on returns. The
effect is easiest to see by comparing a scheme's direct and regular plan NAV series over several years.

Other plan and option labels you may see:
- "Growth" option: income remains in the scheme and NAV reflects total growth.
- "IDCW" (income distribution cum capital withdrawal) option: the scheme may distribute income, which
  reduces NAV when a payout occurs.
- "Direct" vs "Regular" plan: as described above.

FundLens tags each scheme with plan and option from the AMFI master data. Expense ratio values are not part
of the FundLens dataset; consult the scheme information document or the AMFI/AMC website for the current
expense ratio. Comparing a direct plan with a regular plan of the same scheme in FundLens quickly illustrates
how the two NAV paths differ over time.
""".strip(),
    },
    {
        "title": "Risk, diversification and asset allocation basics",
        "doc_type": "fundlens_guide",
        "source": SEED_SOURCE,
        "publication_date": SEED_PUBLICATION_DATE,
        "content": """
Every mutual fund investment carries risk. Common categories include:
- Market risk: the value of the fund's holdings can fall when the broader market falls.
- Credit risk: bonds held by the fund may default or be downgraded.
- Interest rate risk: bond prices generally fall when interest rates rise.
- Concentration risk: a portfolio concentrated in few securities, sectors or companies can swing more sharply.
- Liquidity risk: some securities may be hard to sell at a fair price when markets are stressed.

Different fund categories hold different mixes of these risks. Equity schemes are generally more exposed to
market risk, debt schemes to credit and interest rate risk, and hybrid schemes combine both. The SEBI-mandated
riskometer labels each scheme's risk level based on its portfolio and is published in the scheme information
document.

Diversification means spreading money across investments so that no single security, sector or asset class
dominates the outcome. Diversification within a fund is handled by the fund manager under the scheme's
mandate. Diversification across funds and asset classes is an investor's decision: holding several equity
funds with similar portfolios may add little diversification, while combining equity, debt and other asset
classes can reduce how much any one market event affects the whole portfolio. Asset allocation describes how
a portfolio is divided across these asset classes, and it is one of the main drivers of a portfolio's overall
risk and return profile.

FundLens provides historical analytics for individual schemes and factual comparisons between funds. It does
not know your income, goals, liabilities, tax situation or ability to tolerate losses, so it cannot tell you
what allocation or fund is suitable for you. For personalised asset allocation and fund selection, consult a
SEBI-registered investment adviser.
""".strip(),
    },
    {
        "title": "Limitations of historical performance and how FundLens frames AI answers",
        "doc_type": "fundlens_guide",
        "source": SEED_SOURCE,
        "publication_date": SEED_PUBLICATION_DATE,
        "content": """
Past performance is widely quoted but easy to over-read. Several limitations matter when interpreting
historical mutual fund metrics:
1. History is a single sample path. A fund's realized returns reflect the specific market conditions of its
   history; different future conditions can produce very different outcomes.
2. The measurement window changes the story. A fund can look strong over five years and weak over three,
   depending on what happened at the start and end dates.
3. Data coverage varies. FundLens computes analytics only from the NAV history it holds. It marks metrics as
   insufficient data when there are not enough observations instead of estimating them. Latest NAV data is
   available for all schemes from the AMFI master, while long histories are ingested for a curated watchlist.
4. Scheme changes are not always visible in NAV data. Mergers, changes in mandate, fund manager changes or
   changes in expense ratio can alter a fund's risk profile without necessarily showing up clearly in a single
   historical series.
5. Historical NAV returns are before personal taxes and exit loads, which differ by investor and holding
   period.

FundLens separates facts from commentary. All numeric metrics (CAGR, period returns, volatility, maximum
drawdown, Sharpe ratio, rolling return statistics) are computed by the backend analytics engine from AMFI NAV
data using a documented, versioned methodology. The AI layer never calculates metrics itself: it receives the
verified numbers and retrieved educational notes, explains them in plain language and is instructed not to
give personalised recommendations or predict returns. A post-generation guardrail replaces answers that
contain advice, return predictions or guarantee language with a safe educational fallback, and citations are
validated against the documents actually retrieved.
""".strip(),
    },
    {
        "title": "When and how to consult a SEBI-registered investment adviser",
        "doc_type": "fundlens_guide",
        "source": SEED_SOURCE,
        "publication_date": SEED_PUBLICATION_DATE,
        "content": """
FundLens is an educational analytics tool. It can help you understand what historical metrics mean and how
two funds' risk and return profiles compare factually. It cannot decide whether a fund is suitable for you.

Personalised investment advice in India is regulated by SEBI. An individual or firm providing personalised
investment advice for a fee must be registered with SEBI as an Investment Adviser (commonly called a
SEBI-registered investment adviser or RIA). Registered advisers are subject to conduct, disclosure and
record-keeping requirements, and you can verify their registration on the SEBI website.

A useful conversation with an adviser typically covers your financial goals and time horizons, income and
expenses, existing investments and loans, tax situation, and how you would react to a temporary 20-30% fall in
the value of your investments. Risk tolerance is not just a questionnaire score: it is the ability and
willingness to stay invested through drawdowns.

Before acting on any recommendation, good questions to ask include:
1. What is the adviser's fee structure and are there any conflicts of interest?
2. Which products are recommended and why, and what alternatives were considered?
3. What risks could cause this plan to fall short of my goals?
4. How often will the plan be reviewed and under what circumstances should it change?

If you prefer to manage investments yourself, use educational resources, read scheme information documents
and consider the historical metrics in FundLens as one input among many. Whatever you decide, ensure the
decision is yours and that you understand the risks. This note is educational information only and is not
investment advice.
""".strip(),
    },
]
