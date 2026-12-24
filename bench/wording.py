"""How a redesign might reword each control, and what a tempting but wrong neighbour might say.

Written by hand before any repair system was run. Two versions of each. Text the user typed, such as
a task title, is never reworded: a redesign only adds to it.
"""

REWORDINGS: dict[str, tuple[str, str]] = {
    "Close this task": ("Mark as complete", "Finish task"),
    "Yes": ("Confirm", "Continue"),
    "Activity stream": ("History", "Recent activity"),
    "Issues 3": ("Tickets (3)", "3 open issues"),
    "New Issue": ("Open a ticket", "Report issue"),
    "Title": ("Name", "Heading"),
    "Create Issue": ("Submit ticket", "Post issue"),
    "Labels": ("Tags", "Manage labels"),
    "Delete": ("Remove", "Move to trash"),
    "Projects": ("Lists", "All projects"),
    "Add a new task…": ("What needs doing?", "New to-do"),
    "Add": ("Save task", "Create task"),
    "Mark task done!": ("Complete", "Mark as finished"),
    "Set Priority": ("Importance", "Change urgency"),
    "New label": ("Create tag", "Add a label"),
    "Create": ("Add", "Save as new"),
    "Edit": ("Settings", "Modify"),
    "Project Title": ("Name", "Project name"),
    "Save": ("Update", "Apply changes"),
    "Do it!": ("Delete permanently", "Yes, delete it"),
    "Create Create a recipe manually": ("Start from scratch", "New blank recipe"),
    "Recipe Name": ("Title", "What is it called?"),
    "Description": ("Summary", "About this recipe"),
    "Confirm": ("Yes, delete", "OK"),
    "Shopping Lists": ("Groceries", "My lists"),
    "Manage User Profile": ("Edit account", "Personal details"),
    "Full Name": ("Display name", "Your name"),
    "Update": ("Save profile", "Apply"),
}

# Wrong neighbours that share words with the original.
DECOYS: dict[str, tuple[str, str]] = {
    "Close this task": ("Close this window", "Close all tasks"),
    "Yes": ("Yes to all", "Not yet"),
    "Activity stream": ("Activity settings", "Export activity"),
    "Issues 3": ("Closed issues 3", "Issue templates"),
    "New Issue": ("New Issue template", "Import issues"),
    "Create Issue": ("Create Issue template", "Create draft"),
    "Labels": ("Label templates", "Archived labels"),
    "Delete": ("Delete draft", "Undelete"),
    "Projects": ("Archived projects", "Project templates"),
    "Add": ("Add many", "Add template"),
    "Mark task done!": ("Mark task as favourite", "Mark all done"),
    "Set Priority": ("Set Default Priority", "Clear priority"),
    "New label": ("New label group", "Import labels"),
    "Create": ("Create and add another", "Create template"),
    "Edit": ("Edit history", "Edit background"),
    "Save": ("Save as draft", "Save as copy"),
    "Do it!": ("Do it later", "Archive it instead"),
    "Create Create a recipe manually": ("Create a recipe book", "Create a meal plan"),
    "Confirm": ("Confirm and archive", "Confirm later"),
    "Shopping Lists": ("Shopping history", "Shared lists"),
    "Manage User Profile": ("Manage users", "Manage profile pictures"),
    "Update": ("Update password", "Check for updates"),
}

# Names that are really user data although they are not an input of the workflow.
USER_DATA = {"amber/notes"}
