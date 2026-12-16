"""Two presentations of the same client groups, with no external resources."""

from html import escape
from pathlib import Path
from string import Template


class Counts:
    def __init__(self, issues):
        self.total = self.critical = self.completed = self.pending = 0
        for issue in issues:
            self.total += 1
            self.critical += issue.priority == "Critical"
            self.completed += issue.state == "completed"
            self.pending += issue.state == "pending"
        self.other = self.total - self.completed - self.pending
        self.rate = round(100 * self.completed / self.total) if self.total else 0


def period(start, end):
    return f"{start:%d %b %Y}, 9 PM – {end:%d %b %Y}, 9 PM IST"


def note(skipped):
    if not skipped:
        return ""
    return (f'<p class="note">Excluded {skipped} tracker row(s) with a date but no time. '
            'Their reporting window could not be determined.</p>')


def request_info(issue):
    # The default sub-request repeats the purpose of the report on nearly every row.
    title = issue.request if issue.request.casefold() != "customer request for video" else ""
    details = escape(issue.details or issue.request)
    if title and issue.details and title != issue.details:
        details = f"<b>{escape(title)}</b><br>{details}"
    if issue.remarks:
        details += f'<div style="margin-top:4px;color:#596862">Remarks · {escape(issue.remarks)}</div>'
    return details


def raised_at(issue):
    return issue.raised.strftime("%d %b, %I:%M %p").replace(", 0", ", ")


def browser_row(issue):
    priority = "critical" if issue.priority == "Critical" else "regular"
    return f"""<tr data-state="{issue.state}" data-priority="{priority}">
    <th scope="row">{escape(issue.vehicle)}<time>{raised_at(issue)}</time></th>
    <td class="info">{request_info(issue)}</td>
    <td class="update">{escape(issue.status)}</td>
    <td class="outcome"><span class="badge {issue.state}">{escape(issue.label)}</span>
        <span class="priority {priority}">{escape(issue.priority)}</span></td>
    </tr>"""


def browser_page(clients, start, end, skipped, counts):
    links, groups = [], []
    for number, client in enumerate(clients):
        name = escape(client.name)
        stats = Counts(client.issues)
        count = f'{stats.total} request{"s" if stats.total != 1 else ""}'
        links.append(f"""<button type="button" data-client="{number}" aria-pressed="false">
            <span>{name}</span><b>{stats.total}</b></button>""")
        rows = "".join(browser_row(issue) for issue in client.issues)
        groups.append(f"""<section data-group="{number}" aria-labelledby="name-{number}">
          <div class="grouphead">
            <h2 id="name-{number}">{name}</h2>
            <span class="count">{count}</span>
            <span class="breakdown">{stats.completed} completed · {stats.pending} pending{
                f' · {stats.other} other' if stats.other else ''}</span>
          </div>
          <table aria-labelledby="name-{number}">
            <thead><tr><th scope="col">Vehicle / raised</th><th scope="col">Request details</th>
              <th scope="col">Latest update</th><th scope="col">Status / priority</th></tr></thead>
            <tbody>{rows}</tbody>
          </table>
        </section>""")

    template = Template(Path(__file__).with_name("report.html").read_text(encoding="utf-8"))
    return template.substitute(
        end=end.strftime("%d %b %Y"), period=period(start, end), note=note(skipped),
        clients=len(clients), links="".join(links), groups="".join(groups),
        total=counts.total, completed=counts.completed, pending=counts.pending,
        critical=counts.critical, other=counts.other, rate=counts.rate,
        empty="" if clients else "<p>No customer footage requests in this reporting window.</p>",
    )


def email_row(issue):
    cell = 'style="padding:11px 10px;border-bottom:1px solid #e1e8e5;vertical-align:top"'
    color = {"completed": "#087153", "pending": "#945407", "other": "#596862"}[issue.state]
    priority = "#ba3634" if issue.priority == "Critical" else "#596862"
    return f"""<tr>
    <td {cell}><b>{escape(issue.vehicle)}</b><br><span style="color:#596862">{raised_at(issue)}</span></td>
    <td {cell}>{request_info(issue)}</td><td {cell}>{escape(issue.status)}</td>
    <td {cell}><b style="color:{color}">{escape(issue.label)}</b><br>
        <span style="color:{priority}">{escape(issue.priority)}</span></td>
    </tr>"""


def email_body(clients, start, end, skipped, counts):
    groups = []
    for client in clients:
        stats = Counts(client.issues)
        rows = "".join(email_row(issue) for issue in client.issues)
        groups.append(f"""<h2 style="font-size:16px;color:#12372c;margin:24px 0 6px">
          {escape(client.name)} &nbsp; <span style="font-size:13px;color:#52655d;font-weight:400">
          {stats.total} total · {stats.completed} completed · {stats.pending} pending · {stats.critical} critical</span></h2>
          <table width="100%" cellspacing="0" cellpadding="0" style="font-size:13px;line-height:1.5;
            table-layout:fixed;border-collapse:collapse;text-align:left;overflow-wrap:anywhere;word-break:break-word">
          <thead><tr bgcolor="#e8f4ef" style="color:#234a3d">
          <th width="19%" style="padding:8px">Vehicle / raised</th>
          <th width="35%" style="padding:8px">Request details</th>
          <th width="28%" style="padding:8px">Latest update</th>
          <th width="18%" style="padding:8px">Status / priority</th>
          </tr></thead><tbody>{rows}</tbody></table>""")
    content = "".join(groups) or "<p>No customer footage requests in this reporting window.</p>"
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1"><title>Daily footage requests</title>
    <style>@media(max-width:600px){{
      thead{{display:none}} tr,td{{display:block;width:auto!important}} td{{padding:4px!important;border:none!important}}
      tr{{padding:8px 0;border-bottom:1px solid #cddbd5}}
    }}</style></head>
    <body style="font:14px/1.5 Arial,sans-serif;background:#f3f6f5;color:#182d26;margin:0;padding:12px">
    <div style="max-width:1100px;margin:auto;background:white;border:1px solid #dde6e1">
    <div style="background:#102b23;color:white;padding:18px 20px">
    <strong style="color:#79edb6;font-size:21px">cautio</strong> &nbsp; Daily report
    <h1 style="font-size:24px;margin:8px 0 4px">Footage requests</h1>{period(start, end)}</div>
    <div style="padding:16px">
    <strong>{counts.total} requests · {len(clients)} clients · {counts.rate}% complete</strong><br>
    <b style="color:#087153">{counts.completed} completed</b> &nbsp;
    <b style="color:#945407">{counts.pending} pending</b> &nbsp; {counts.other} other &nbsp;
    <b style="color:#ba3634">{counts.critical} critical</b>
    <p>Open the attached <b>daily-report.html</b> in your browser to search, filter or print the report.</p>
    {note(skipped)}{content}</div></div></body></html>"""
