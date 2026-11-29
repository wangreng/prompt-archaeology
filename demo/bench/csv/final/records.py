import csv
import io


def parse_record(line):
    return next(csv.reader(io.StringIO(line)))
