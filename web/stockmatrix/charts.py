"""Price chart for the Analyze view."""
import altair as alt
import pandas as pd


def price_chart(data, show=260):
    """data: [[iso date, close], ...] with at least ~460 points so the 200-day average covers the whole visible range.
    Averages are computed on ALL points, then only the last `show` are drawn; the y axis does not start at zero."""
    df = pd.DataFrame(data, columns=["Date", "Close"])
    df["Date"] = pd.to_datetime(df["Date"])
    df["50-day average"] = df["Close"].rolling(50).mean()
    df["200-day average"] = df["Close"].rolling(200).mean()
    long = df.tail(show).melt("Date", var_name="Series", value_name="Price (Rs)").dropna()
    names = ["Close", "50-day average", "200-day average"]
    base = alt.Chart(long)
    lines = base.mark_line().encode(
        x=alt.X("Date:T", title=None),
        y=alt.Y("Price (Rs):Q", scale=alt.Scale(zero=False), title="Price (Rs)"),
        color=alt.Color("Series:N", scale=alt.Scale(domain=names, range=["#2DD4BF", "#F5B544", "#8AA4FF"]), legend=alt.Legend(title=None, orient="bottom")))
    # one vertical rule per day follows the pointer instantly and carries a single tooltip with all three values
    hover = alt.selection_point(name="hover", fields=["Date"], nearest=True, on="pointerover", clear="pointerout", empty=False)
    rule = base.transform_pivot("Series", value="Price (Rs)", groupby=["Date"])
    for i, n in enumerate(names):          # "n/a" instead of NaN where an average has no value yet
        rule = rule.transform_calculate(**{f"t{i}": f"isValid(datum['{n}']) ? 'Rs ' + format(datum['{n}'], ',.2f') : 'n/a'"})
    rule = (rule.mark_rule(color="#8A97AD", strokeWidth=1)
            .encode(x="Date:T", opacity=alt.condition(hover, alt.value(0.9), alt.value(0)),
                    tooltip=[alt.Tooltip("Date:T", title="Day", format="%a, %d %b %Y")] + [alt.Tooltip(f"t{i}:N", title=n) for i, n in enumerate(names)])
            .add_params(hover))
    dots = lines.mark_circle(size=60).encode(opacity=alt.condition(hover, alt.value(1), alt.value(0)), tooltip=alt.value(None)).transform_filter(hover)
    return alt.layer(lines, rule, dots).properties(height=340)


def financials_chart(years, revenue, profit, title="Revenue and profit (Rs crore)"):
    """Grouped bars of yearly or quarterly revenue and net profit; periods with no value are skipped."""
    rows = [{"Period": y, "Metric": m, "Rs crore": v} for y, r, p in zip(years, revenue, profit)
            for m, v in (("Revenue", r), ("Net profit", p)) if v is not None]
    if not rows:
        return None
    df = pd.DataFrame(rows)
    return alt.Chart(df).mark_bar().encode(
        x=alt.X("Period:N", sort=list(dict.fromkeys(years)), title=None, axis=alt.Axis(labelAngle=0)),
        xOffset="Metric:N", y=alt.Y("Rs crore:Q", title=None),
        color=alt.Color("Metric:N", scale=alt.Scale(domain=["Revenue", "Net profit"], range=["#4F6D9A", "#2DD4BF"]), legend=alt.Legend(title=None, orient="bottom")),
        tooltip=["Period:N", "Metric:N", alt.Tooltip("Rs crore:Q", format=",.2f")]).properties(height=240, title=title)
